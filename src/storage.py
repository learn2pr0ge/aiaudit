"""
Функции работы с файлами

"""


import datetime
import json
import os
import uuid
import fitz

UPLOAD_FOLDER = "data/uploads"

# Функция создания check_id

def create_check_id():
    return uuid.uuid4().hex[:8]

# Функция получения информации о pdf
def get_pdf_info(file_path):
    document = fitz.open(file_path)
    pages = document.page_count
    text_lenght = 0
    for page in document:
        text_lenght = text_lenght + len(page.get_text().strip())
    document.close()

    has_text = text_lenght > 50 * pages
    return pages, has_text

# функция сохранения файлов

def save_files(check_id, uploaded_files):
    # uploaded_files - список пар (doc_type, файл из формы)
    check_folder = os.path.join(UPLOAD_FOLDER, check_id)
    if not os.path.exists(check_folder):
        os.makedirs(check_folder, exist_ok=True)

    files_info = []
    type_counter = {}

    for doc_type, uploaded_file in uploaded_files:
        extension = os.path.splitext(uploaded_file.filename)[1].lower()
        # пример первого файла - invoice.pdf второго invoice_2.pdf итд

        if doc_type in type_counter:
            type_counter[doc_type] += 1
            file_name = doc_type + "_" + str(type_counter[doc_type]) + extension
        else:
            type_counter[doc_type] = 1
            file_name = doc_type + extension

        file_path = os.path.join(check_folder, file_name)
        uploaded_file.save(file_path)
        # Проверка текстового слоя в PDF
        if extension == ".pdf":
            pages, has_text = get_pdf_info(file_path)
        else:
            pages = None
            has_text = True

        files_info.append({
            "file_name": file_name,
            "original_name": uploaded_file.filename,
            "doc_type": doc_type,
            "pages": pages,
            "has_text": has_text,
        })
    return files_info

# функция создания meta.json
def create_meta(check_id, title, files_info):
    meta = {
        "check_id": check_id,
        "title": title,
        "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "files": files_info,
    }
    # open в режиме "w" перезапишет файл, если он уже существует
    meta_path = os.path.join(UPLOAD_FOLDER, check_id, "meta.json")
    with open(meta_path, "w", encoding='utf-8') as meta_file:
        json.dump(meta, meta_file, ensure_ascii=False, indent=2)

    return meta

# функция загрузки файла meta.json

def load_meta(check_id):
    meta_path = os.path.join(UPLOAD_FOLDER, check_id, "meta.json")
    if not os.path.exists(meta_path):
        raise FileNotFoundError(meta_path)

    with open(meta_path, "r", encoding='utf-8') as meta_file:
        return json.load(meta_file)

# функция вывода проверок файлов

def get_all_checks():
    checks = []
    if not os.path.isdir(UPLOAD_FOLDER):
        return checks
    # вывод всех проверок
    for check_id in os.listdir(UPLOAD_FOLDER):
        # в папке uploads могут лежать посторонние файлы, берём только папки проверок
        check_folder = os.path.join(UPLOAD_FOLDER, check_id)
        if not os.path.isdir(check_folder):
            continue
        try:
            meta = load_meta(check_id)
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        checks.append(meta)
    checks.reverse()
    return checks







