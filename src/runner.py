"""Файл запускай пайплайна и проверки статуса"""

import json
import threading
from pathlib import Path

from pipeline.extract import extract_check
from pipeline.parse import parse_check
from pipeline.run_checks import run_checks


# Функция сохранения статуса
def save_status(meta_dir, stage, done=False, error=None):
    status = {"stage": stage, "done": done, "error": error}
    with open(Path(meta_dir) / "status.json", "w", encoding="utf-8") as file:
        json.dump(status, file, ensure_ascii=False)


# Функция чтения статуса
def read_status(meta_dir):
    status_path = Path(meta_dir) / "status.json"
    if not status_path.exists():
        return {"stage": "Не запущенно", "done": False, "error": None}
    try:
        with open(status_path, encoding="utf-8", errors="replace") as file:
            return json.load(file)
    except (UnicodeDecodeError, json.JSONDecodeError, OSError):
        return {"stage": "Выполняется...", "done": False, "error": None}


# функция запуска пайплана
def run_pipeline(meta_dir):
    try:
        save_status(meta_dir, "Разбор документов")
        parse_check(meta_dir)
        save_status(
            meta_dir, "Разбор документов завершен. \n Запуск извлечения сущностей."
        )
        extract_check(meta_dir)
        save_status(meta_dir, "Извлечение завершено. \n Запуск проверок.")
        run_checks(meta_dir)
        save_status(meta_dir, "Готово", done=True)
    except Exception as error:
        save_status(meta_dir, "Ошибка", done=True, error=str(error))


# функция обертка запуска пайплана в поток
def start_pipeline(meta_dir):
    status = read_status(meta_dir)
    if status["stage"] != "Не запущенно" and not status["done"]:
        return
    save_status(meta_dir, "В очереди")
    thread = threading.Thread(target=run_pipeline, args=(meta_dir,), daemon=True)
    thread.start()
