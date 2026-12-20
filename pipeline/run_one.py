"""
Запуск проверки одного комплекта из папки с PDF через командную строку.
Удобно, когда нужно быстро прогнать свои документы, не загружая их через сайт.

Тип каждого документа определяется по имени файла. Для надёжности можно
добавить в начало имени префикс типа, например contract_договор.pdf.

Запуск:
    python -m pipeline.run_one путь/к/папке
После прогона комплект появится и в веб-интерфейсе по адресу /report/<id>.
"""

import json
import shutil
import sys
import uuid
from datetime import datetime
from pathlib import Path

import fitz

from pipeline.parse import parse_check
from pipeline.extract import extract_check
from pipeline.run_checks import run_checks

UPLOAD_DIR = Path("data/uploads")

# известные префиксы типа в начале имени файла
DOC_TYPE_PREFIXES = [
    "contract", "act", "invoice", "content_report", "fin_report",
]


# определяем тип документа по имени файла
def detect_doc_type(file_name):
    lower_name = file_name.lower()

    for prefix in DOC_TYPE_PREFIXES:
        if lower_name.startswith(prefix):
            return prefix

    if lower_name.startswith("договор"):
        return "contract"
    if "упд" in lower_name:
        return "act"
    if lower_name.startswith("акт") or "сдачи" in lower_name:
        return "act"
    if "содержательн" in lower_name:
        return "content_report"
    if "финансов" in lower_name:
        return "fin_report"
    if "счет" in lower_name or "счёт" in lower_name:
        return "invoice"
    return None


def get_pdf_info(file_path):
    document = fitz.open(file_path)
    pages = document.page_count
    text_length = 0
    for page in document:
        text_length = text_length + len(page.get_text().strip())
    document.close()
    has_text = text_length > 50 * pages
    return pages, has_text


# копируем файлы комплекта в data/uploads и пишем meta.json
def build_check(source_dir):
    check_id = uuid.uuid4().hex[:8]
    check_folder = UPLOAD_DIR / check_id
    check_folder.mkdir(parents=True, exist_ok=True)

    files_info = []
    type_counter = {}

    for source_file in sorted(Path(source_dir).iterdir()):
        if source_file.suffix.lower() != ".pdf":
            continue

        doc_type = detect_doc_type(source_file.name)
        if doc_type is None:
            print("run_one: не удалось определить тип файла", source_file.name)
            continue

        if doc_type in type_counter:
            type_counter[doc_type] += 1
            file_name = doc_type + "_" + str(type_counter[doc_type]) + ".pdf"
        else:
            type_counter[doc_type] = 1
            file_name = doc_type + ".pdf"

        shutil.copy(source_file, check_folder / file_name)
        pages, has_text = get_pdf_info(check_folder / file_name)

        files_info.append({
            "file_name": file_name,
            "original_name": source_file.name,
            "doc_type": doc_type,
            "pages": pages,
            "has_text": has_text,
        })
        print("run_one:", source_file.name, "->", doc_type)

    meta = {
        "check_id": check_id,
        "title": Path(source_dir).name,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "files": files_info,
    }
    with open(check_folder / "meta.json", "w", encoding="utf-8") as file:
        json.dump(meta, file, ensure_ascii=False, indent=2)

    return check_id, check_folder


# короткая сводка по найденным замечаниям
def print_summary(check_id, check_folder):
    findings_path = check_folder / "findings.json"
    if not findings_path.exists():
        print("run_one: замечания не сформировались")
        return

    with open(findings_path, encoding="utf-8") as file:
        findings = json.load(file)

    print()
    print("Найдено замечаний:", len(findings))
    for finding in findings:
        print("  -", finding.get("check"), "|", finding.get("title"))

    print()
    print("Файл замечаний:", findings_path)
    print("Отчёт в интерфейсе: /report/" + check_id)


def main():
    if len(sys.argv) != 2:
        print("Использование: python -m pipeline.run_one путь/к/папке")
        sys.exit(1)

    source_dir = sys.argv[1]
    if not Path(source_dir).is_dir():
        print("run_one: папка не найдена", source_dir)
        sys.exit(1)

    check_id, check_folder = build_check(source_dir)
    parse_check(check_folder)
    extract_check(check_folder)
    run_checks(check_folder)
    print_summary(check_id, check_folder)


if __name__ == "__main__":
    main()
