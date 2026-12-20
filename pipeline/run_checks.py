import json
import logging
import sys

from pathlib import Path
from pipeline.checks import RULE_CHECKS, get_all_checks
from pipeline.llm import llm_available


logger = logging.getLogger(__name__)


def run_checks(folder):
    folder = Path(folder)

    with open(folder / "entities.json", encoding="utf-8") as file:
        entities = json.load(file)

    with open(folder / "blocks.json", encoding="utf-8") as file:
        blocks = json.load(file)

    # Путь к комплекту нужен проверкам, которые читают страницы по картинке.
    # Это служебное поле, в файл сущностей оно не сохраняется
    entities["_check_dir"] = str(folder)

    # Без LLM запускаем только правила: проверки через LLM не нужны
    # и не тратим время на загрузку тяжёлой модели эмбеддингов
    with_llm = llm_available()
    if with_llm:
        checks = get_all_checks()
    else:
        logger.info("run_checks: LLM недоступна, запускаем только правила")
        checks = RULE_CHECKS

    # Запоминаем фактический режим работы, чтобы интерфейс показывал его точно,
    # а не угадывал по наличию обоснований от LLM в замечаниях
    mode_path = folder / "mode.json"
    with open(mode_path, "w", encoding="utf-8") as file:
        json.dump({"with_llm": with_llm}, file, ensure_ascii=False)

    findings = []

    # Собираем результаты всех зарегистрированных проверок
    for check in checks:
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