import csv
import json
import argparse
from pathlib import Path
import re

from pipeline.checks import RULE_CHECKS, LLM_CHECK_NAMES


# Имена всех проверок берём из реестра правил и списка LLM-проверок,
# не импортируя тяжёлый модуль эмбеддингов. Новые проверки сразу в метрике
def get_check_names():
    names = []
    for check in RULE_CHECKS:
        names.append(check.__name__)
    for name in LLM_CHECK_NAMES:
        names.append(name)
    return names


CHECK_NAMES = get_check_names()


def load_json(path):
    with open(path, encoding="utf-8") as file:
        return json.load(file)


# Берём в знаменатель все размеченные заказчиком проблемы из комментариев,
# кроме помеченных none: заказчик сам признал их неподдерживаемыми.
# Проблемы, для которых проверка ещё не написана, остаются в знаменателе
# и честно считаются пропусками, как их видит заказчик в комментариях
def load_ground_truth():
    ground_truth = []

    with open("eval/ground_truth.csv", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        for row in reader:
            if row["check"] != "none":
                ground_truth.append(row)

    return ground_truth


# Берём готовые замечания из findings.json, который создаёт полный пайплайн.
# Так в метрику попадают и правила, и проверки через LLM.
def collect_findings(folder):
    findings_path = folder / "findings.json"
    if findings_path.exists():
        return load_json(findings_path)

    return []

def load_matching_rules():
    rules = {}

    with open("eval/matching_rules.csv", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)

        for row in reader:
            rules[row["gt_id"]] = row

    return rules


def matches_rule(finding, rule):
    if rule is None:
        return True

    values = []

    if rule["field"] == "quote":
        for source in finding.get("sources", []):
            values.append(str(source.get("quote") or ""))

    else:
        values.append(str(finding.get(rule["field"]) or ""))

    for value in values:
        if re.search(rule["pattern"], value, re.IGNORECASE):
            return True

    return False

def matches_ground_truth(finding, expected, rules):
    if finding.get("check") != expected["check"]:
        return False

    rule = rules.get(expected["gt_id"])

    if not matches_rule(finding, rule):
        return False

    for source in finding.get("sources", []):
        document = Path(source.get("doc") or "").stem

        if document != expected["doc_type"]:
            continue

        if not expected["page"]:
            return True

        if str(source.get("page")) == expected["page"]:
            return True

    return False


def calculate_metrics(tp, fp, fn):
    precision = 0
    recall = 0
    f1 = 0

    if tp + fp > 0:
        precision = tp / (tp + fp)

    if tp + fn > 0:
        recall = tp / (tp + fn)

    if precision + recall > 0:
        f1 = 2 * precision * recall / (precision + recall)

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4)
    }


def evaluate_contract(contract, error_folder, accepted_folder):
    ground_truth = load_ground_truth()
    rules = load_matching_rules()
    expected_errors = []

    for expected in ground_truth:
        if expected["contract"] == contract:
            expected_errors.append(expected)

    error_findings = collect_findings(error_folder)
    accepted_findings = collect_findings(accepted_folder)

    matched_ids = set()
    matches = []
    unmatched = []

    # Каждая эталонная ошибка засчитывается только один раз
    for finding in error_findings:
        matched = False

        for expected in expected_errors:
            expected_id = expected["gt_id"]

            if expected_id in matched_ids:
                continue

            if matches_ground_truth(finding, expected, rules):
                matched_ids.add(expected_id)

                matches.append({
                    "gt_id": expected_id,
                    "finding": finding
                })

                matched = True
                break

        if not matched:
            unmatched.append(finding)

    missed = []

    for expected in expected_errors:
        if expected["gt_id"] not in matched_ids:
            missed.append(expected)

    duplicates = []
    other_unmatched = []

    # Отделяем повторные совпадения с уже найденными ошибками
    for finding in unmatched:
        duplicate = False

        for expected in expected_errors:
            if expected["gt_id"] not in matched_ids:
                continue

            if matches_ground_truth(finding, expected, rules):
                duplicate = True
                break

        if duplicate:
            duplicates.append(finding)
        else:
            other_unmatched.append(finding)

    tp = len(matched_ids)
    fp = len(unmatched) + len(accepted_findings)
    fn = len(missed)

    return {
        "contract": contract,
        "metrics": calculate_metrics(tp, fp, fn),
        "error_findings": len(error_findings),
        "accepted_findings": len(accepted_findings),
        "matches": matches,
        "unmatched": unmatched,
        "accepted_warnings": accepted_findings,
        "missed": missed,
        "duplicate_count": len(duplicates),
        "duplicates": duplicates,
        "other_unmatched_count": len(other_unmatched),
        "other_unmatched": other_unmatched
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--pair",
        nargs=3,
        action="append",
        required=True,
        metavar=("CONTRACT", "ERROR_FOLDER", "ACCEPTED_FOLDER")
    )

    args = parser.parse_args()

    results = []
    total_tp = 0
    total_fp = 0
    total_fn = 0

    for contract, error_folder, accepted_folder in args.pair:
        result = evaluate_contract(
            contract,
            Path(error_folder),
            Path(accepted_folder)
        )

        results.append(result)
        metrics = result["metrics"]

        total_tp += metrics["tp"]
        total_fp += metrics["fp"]
        total_fn += metrics["fn"]

        print(f"Договор {contract}: {metrics}")
        print("Потенциальные дубли:", result["duplicate_count"])
        print("Остальные лишние замечания:", result["other_unmatched_count"])
        print("Замечания на принятых:", result["accepted_findings"])

    total = calculate_metrics(total_tp, total_fp, total_fn)

    report = {
        "matching_method": "check_document_page",
        "requires_manual_validation": True,
        "contracts": results,
        "total": total
    }

    with open("eval/metrics.json", "w", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=False, indent=2)

    print("\nОбщий результат:", total)
    print("Результаты сохранены в eval/metrics.json")


if __name__ == "__main__":
    main()