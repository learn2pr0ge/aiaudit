"""
Прогон всех шести комплектов и подсчёт метрик одной командой.
Нужен, чтобы после каждой правки видеть, вырос ли recall и
не появились ли ложные замечания на принятых комплектах.

Запуск:
    python -m eval.run_all            # только метрики по готовым entities.json
    python -m eval.run_all --reparse  # сначала переразбор данных, потом метрики
"""

import argparse
from pathlib import Path

from pipeline.parse import parse_check
from pipeline.extract import extract_check
from pipeline.run_checks import run_checks
from eval.evaluate import evaluate_contract, calculate_metrics


# Соответствие договоров и папок: (номер, комплект с ошибками, принятый комплект)
CONTRACT_FOLDERS = [
    ("1", "data/uploads/gt_d1_err", "data/uploads/gt_d1_ok"),
    ("2", "data/uploads/gt_d2_err", "data/uploads/gt_d2_ok"),
    ("3", "data/uploads/gt_d3_err", "data/uploads/gt_d3_ok"),
]


# Переразбор одного комплекта. parse_check заново читает PDF и делает OCR,
# это долго. Если правки касались только извлечения и проверок,
# блоки не меняются и parse можно пропустить. Если правки только в проверках,
# можно пропустить и extract (сущности остаются прежними)
def reparse_folder(folder, with_parse=True, with_extract=True):
    print(f"Переразбор {folder}")
    if with_parse:
        parse_check(folder)
    if with_extract:
        extract_check(Path(folder))
    run_checks(folder)


def reparse_all(with_parse=True, with_extract=True):
    for contract, error_folder, accepted_folder in CONTRACT_FOLDERS:
        reparse_folder(error_folder, with_parse, with_extract)
        reparse_folder(accepted_folder, with_parse, with_extract)


# Печатаем, какие эталонные ошибки нашли, а какие пропустили
def print_contract_result(result):
    metrics = result["metrics"]
    contract = result["contract"]

    print(f"\n=== Договор {contract} ===")
    print(f"  recall={metrics['recall']}  precision={metrics['precision']}  "
          f"tp={metrics['tp']} fp={metrics['fp']} fn={metrics['fn']}")

    found_ids = []
    for match in result["matches"]:
        found_ids.append(match["gt_id"])
    found_ids.sort()
    print(f"  Найдено: {found_ids}")

    missed_ids = []
    for missed in result["missed"]:
        missed_ids.append(missed["gt_id"])
    missed_ids.sort()
    print(f"  Пропущено: {missed_ids}")

    print(f"  Лишние на комплекте с ошибками: {result['other_unmatched_count']}")
    print(f"  Замечаний на принятом: {result['accepted_findings']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reparse", action="store_true",
                        help="переразобрать данные перед подсчётом метрик")
    parser.add_argument("--no-parse", action="store_true",
                        help="при переразборе пропустить медленный parse (OCR)")
    parser.add_argument("--checks-only", action="store_true",
                        help="перезапустить только проверки, без parse и extract")
    args = parser.parse_args()

    if args.reparse:
        with_parse = not args.no_parse and not args.checks_only
        with_extract = not args.checks_only
        reparse_all(with_parse=with_parse, with_extract=with_extract)

    total_tp = 0
    total_fp = 0
    total_fn = 0

    for contract, error_folder, accepted_folder in CONTRACT_FOLDERS:
        result = evaluate_contract(
            contract,
            Path(error_folder),
            Path(accepted_folder),
        )
        print_contract_result(result)

        metrics = result["metrics"]
        total_tp += metrics["tp"]
        total_fp += metrics["fp"]
        total_fn += metrics["fn"]

    total = calculate_metrics(total_tp, total_fp, total_fn)
    print("\n=== Итого ===")
    print(f"  recall={total['recall']}  precision={total['precision']}  "
          f"tp={total['tp']} fp={total['fp']} fn={total['fn']}")


if __name__ == "__main__":
    main()
