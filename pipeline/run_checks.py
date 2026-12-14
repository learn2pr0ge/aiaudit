import json
import logging
import sys

from pathlib import Path
from pipeline.checks import CHECKS


logger = logging.getLogger(__name__)


def run_checks(folder):
    folder = Path(folder)

    with open(folder / "entities.json", encoding="utf-8") as file:
        entities = json.load(file)

    with open(folder / "blocks.json", encoding="utf-8") as file:
        blocks = json.load(file)

    findings = []

    # Собираем результаты всех зарегистрированных проверок
    for check in CHECKS:
        check_findings = check(entities, blocks)
        findings.extend(check_findings)

        logger.info(
            f"{check.__name__}: замечаний — {len(check_findings)}"
        )

    # Назначаем единые идентификаторы замечаний
    for number, finding in enumerate(findings, start=1):
        finding["id"] = f"F-{number:03d}"

    findings_path = folder / "findings.json"

    with open(findings_path, "w", encoding="utf-8") as file:
        json.dump(
            findings,
            file,
            ensure_ascii=False,
            indent=2
        )

    logger.info(f"Всего замечаний: {len(findings)}")
    logger.info(f"Результаты сохранены в {findings_path}")

    return findings_path


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s | %(name)s | %(message)s"
    )

    if len(sys.argv) != 2:
        print("Использование: python -m pipeline.run_checks <folder>")
        sys.exit(1)

    run_checks(sys.argv[1])