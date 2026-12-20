"""
Готовит шесть эталонных комплектов из папки temp для оценки качества.
Берёт PDF из temp/Договор N и раскладывает по типам документов,
создаёт комплекты в data/uploads с понятными фиксированными id
и прогоняет пайплайн. Так метрики всегда считаются на одних и тех же данных.

Запуск:
    python -m eval.prepare_samples
"""

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import fitz

from pipeline.parse import parse_check
from pipeline.extract import extract_check
from pipeline.run_checks import run_checks


TEMP_DIR = Path("temp")
UPLOAD_DIR = Path("data/uploads")

# договор, папка с ошибками, папка принятого, id комплекта с ошибками, id принятого
CONTRACTS = [
    ("Договор 1", "С ошибками", "Принятый", "gt_d1_err", "gt_d1_ok"),
    ("Договор 2", "С ошибками", "Принятый", "gt_d2_err", "gt_d2_ok"),
    ("Договор 3", "С ошибками", "Принятый", "gt_d3_err", "gt_d3_ok"),
]


# определяем тип документа по имени файла
def detect_doc_type(file_name):
    lower_name = file_name.lower()

    if lower_name.startswith("договор"):
        return "contract"
    if "упд" in lower_name or "счет-фактура и упд" in lower_name:
        return "act"
    if lower_name.startswith("акт") or "сдачи" in lower_name or "сдачи-приемки" in lower_name:
        return "act"
    if "содержательный" in lower_name:
        return "content_report"
    if "финансов" in lower_name:
        return "fin_report"
    if "счет" in lower_name or "счёт" in lower_name:
        return "invoice"
    return None


# считаем число страниц и наличие текстового слоя
def get_pdf_info(file_path):
    document = fitz.open(file_path)
    pages = document.page_count
    text_length = 0
    for page in document:
        text_length = text_length + len(page.get_text().strip())
    document.close()
    has_text = text_length > 50 * pages
    return pages, has_text


# собираем список исходных файлов комплекта: договор из корня и документы из варианта
def collect_source_files(contract_name, variant):
    source_files = []

    contract_pdf = TEMP_DIR / contract_name / (contract_name + ".pdf")
    if contract_pdf.exists():
        source_files.append(contract_pdf)

    variant_dir = TEMP_DIR / contract_name / variant
    for item in sorted(variant_dir.iterdir()):
        if item.suffix.lower() == ".pdf":
            source_files.append(item)

    return source_files


# раскладываем файлы по типам и сохраняем комплект в data/uploads
def build_check(check_id, title, source_files):
    check_folder = UPLOAD_DIR / check_id
    if check_folder.exists():
        shutil.rmtree(check_folder)
    check_folder.mkdir(parents=True, exist_ok=True)

    files_info = []
    type_counter = {}

    for source_file in source_files:
        doc_type = detect_doc_type(source_file.name)
        if doc_type is None:
            print("prepare_samples: неизвестный тип файла", source_file.name)
            continue

        if doc_type in type_counter:
            type_counter[doc_type] += 1
            file_name = doc_type + "_" + str(type_counter[doc_type]) + ".pdf"
        else:
            type_counter[doc_type] = 1
            file_name = doc_type + ".pdf"

        target_path = check_folder / file_name
        shutil.copy(source_file, target_path)

        pages, has_text = get_pdf_info(target_path)
        files_info.append({
            "file_name": file_name,
            "original_name": source_file.name,
            "doc_type": doc_type,
            "pages": pages,
            "has_text": has_text,
        })

    meta = {
        "check_id": check_id,
        "title": title,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "files": files_info,
    }
    with open(check_folder / "meta.json", "w", encoding="utf-8") as file:
        json.dump(meta, file, ensure_ascii=False, indent=2)

    return check_folder


# прогоняем комплект через весь пайплайн
def run_pipeline(check_folder):
    print("prepare_samples: разбор", check_folder)
    parse_check(check_folder)
    extract_check(check_folder)
    run_checks(check_folder)


def main():
    for contract_name, err_variant, ok_variant, err_id, ok_id in CONTRACTS:
        err_files = collect_source_files(contract_name, err_variant)
        ok_files = collect_source_files(contract_name, ok_variant)

        err_folder = build_check(err_id, contract_name + " с ошибками", err_files)
        ok_folder = build_check(ok_id, contract_name + " принятый", ok_files)

        run_pipeline(err_folder)
        run_pipeline(ok_folder)

    print("Готово. Эталонные комплекты собраны в data/uploads")


if __name__ == "__main__":
    main()
