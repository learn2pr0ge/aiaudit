"""
Чтение дат и периодов со скриншотов содержательного отчёта через LLM-зрение.
Tesseract плохо читает мелкий текст на скриншотах (месяцы, время),
а модель Qwen по картинке видит отчётный период на скриншоте.
"""

import base64
import json
import os

import pymupdf
import requests
from dotenv import load_dotenv

load_dotenv()

llm_url = os.environ.get("LLM_URL")
llm_timeout = int(os.environ.get("LLM_TIMEOUT", "120"))

VISION_MODEL = "amd/Qwen3.8-27B-Quark-AWQ-INT4-W4A16"

MONTH_TO_NUMBER = {
    "январь": 1, "января": 1,
    "февраль": 2, "февраля": 2,
    "март": 3, "марта": 3,
    "апрель": 4, "апреля": 4,
    "май": 5, "мая": 5,
    "июнь": 6, "июня": 6,
    "июль": 7, "июля": 7,
    "август": 8, "августа": 8,
    "сентябрь": 9, "сентября": 9,
    "октябрь": 10, "октября": 10,
    "ноябрь": 11, "ноября": 11,
    "декабрь": 12, "декабря": 12,
}

VISION_PROMPT = (
    "На странице отчёта есть скриншоты систем email-рассылок. "
    "Найди отчётные периоды — месяц и год, которые видны в фильтрах, "
    "заголовках или на скриншотах (например \"октябрь 2025\"). "
    "Верни список found_periods. Если периодов не видно, верни пустой список."
)

VISION_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "periods",
        "schema": {
            "type": "object",
            "properties": {
                "found_periods": {"type": "array", "items": {"type": "string"}}
            },
            "required": ["found_periods"],
        },
    },
}


# рендерим страницу PDF в PNG и кодируем в base64 для отправки модели
def render_page_base64(pdf_path, page_index, dpi=200):
    document = pymupdf.open(pdf_path)
    try:
        page = document[page_index]
        pixmap = page.get_pixmap(dpi=dpi)
        png_bytes = pixmap.tobytes("png")
    finally:
        document.close()
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode()


# спрашиваем модель про периоды на одной странице-картинке
def ask_page_periods(image_base64):
    message_content = [
        {"type": "text", "text": VISION_PROMPT},
        {"type": "image_url", "image_url": {"url": image_base64}},
    ]
    data = {
        "model": VISION_MODEL,
        "messages": [{"role": "user", "content": message_content}],
        "max_tokens": 300,
        "temperature": 0,
        "response_format": VISION_FORMAT,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    try:
        response = requests.post(llm_url, json=data, timeout=llm_timeout)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
        return json.loads(answer)["found_periods"]
    except (requests.RequestException, KeyError, ValueError) as error:
        print("vision: страница не распозналась", error)
        return []


# приводим "октябрь 2025" к виду 2025-10, как остальные даты в entities
def period_text_to_iso(period_text):
    words = period_text.lower().replace("г.", "").split()
    month = None
    year = None
    for word in words:
        if word in MONTH_TO_NUMBER:
            month = MONTH_TO_NUMBER[word]
        if word.isdigit() and len(word) == 4:
            year = int(word)
    if month is None or year is None:
        return None
    return f"{year:04d}-{month:02d}"


# находим scan_ocr-блок нужной страницы содержательного отчёта,
# чтобы привязать найденный период к этому блоку
def find_scan_block(blocks, page_num):
    for block in blocks:
        if block.get("doc_type") != "content_report":
            continue
        if block.get("page") != page_num:
            continue
        if block.get("kind") in ("scan_ocr", "image_ocr"):
            return block
    return None


# пробегаем страницы содержательного отчёта и добавляем периоды,
# прочитанные моделью со скриншотов, в список дат entities
def add_vision_dates(check_dir, entities, blocks):
    content_pages = {}
    content_doc = None
    for block in blocks:
        if block.get("doc_type") != "content_report":
            continue
        content_pages[block.get("page")] = True
        if content_doc is None:
            content_doc = block.get("doc")

    if content_doc is None:
        return entities

    pdf_path = os.path.join(check_dir, content_doc)
    if not os.path.exists(pdf_path):
        print("vision: файл содержательного отчёта не найден", pdf_path)
        return entities

    existing_dates = entities.get("dates") or []

    for page_num in sorted(content_pages.keys()):
        scan_block = find_scan_block(blocks, page_num)
        if scan_block is None:
            continue

        image_base64 = render_page_base64(pdf_path, page_num - 1)
        period_texts = ask_page_periods(image_base64)

        for period_text in period_texts:
            iso_value = period_text_to_iso(period_text)
            if iso_value is None:
                continue

            existing_dates.append({
                "value": iso_value,
                "raw": period_text,
                "page": page_num,
                "src": scan_block.get("id"),
                "from_vision": True,
            })

    entities["dates"] = existing_dates
    return entities


INVOICE_PERIOD_PROMPT = (
    "На изображении счёт на оплату. Найди в таблице с услугами описание "
    "периода, за который выставлен счёт (например \"октябрь\" или \"ноябрь\"). "
    "Верни месяц в поле service_period. Если период не указан, верни пустую строку."
)

INVOICE_PERIOD_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "invoice_period",
        "schema": {
            "type": "object",
            "properties": {"service_period": {"type": "string"}},
            "required": ["service_period"],
        },
    },
}


# спрашиваем модель про период счёта на картинке
def ask_invoice_period(image_base64):
    message_content = [
        {"type": "text", "text": INVOICE_PERIOD_PROMPT},
        {"type": "image_url", "image_url": {"url": image_base64}},
    ]
    data = {
        "model": VISION_MODEL,
        "messages": [{"role": "user", "content": message_content}],
        "max_tokens": 150,
        "temperature": 0,
        "response_format": INVOICE_PERIOD_FORMAT,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    try:
        response = requests.post(llm_url, json=data, timeout=llm_timeout)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
        return json.loads(answer)["service_period"]
    except (requests.RequestException, KeyError, ValueError) as error:
        print("vision: период счёта не распознан", error)
        return ""


# Период услуги в счёте бывает только в таблице-картинке, которую Tesseract
# не читает. Если regex не нашёл период, берём его из счёта через зрение
def add_invoice_period(check_dir, entities, blocks):
    invoice = entities.get("invoice") or {}
    if invoice.get("period_text"):
        return entities

    invoice_doc = None
    for block in blocks:
        if block.get("doc_type") == "invoice":
            invoice_doc = block.get("doc")
            break

    if invoice_doc is None:
        return entities

    pdf_path = os.path.join(check_dir, invoice_doc)
    if not os.path.exists(pdf_path):
        return entities

    image_base64 = render_page_base64(pdf_path, 0)
    period_text = ask_invoice_period(image_base64)

    if period_text and period_text.strip():
        invoice["period_text"] = "за " + period_text.strip()
        entities["invoice"] = invoice

    return entities


TIMESHEET_PROMPT = (
    "На изображении табель учёта рабочего времени. Найди в шапке поле "
    "Номер документа и выпиши этот номер точно как написано. "
    "Верни строго JSON с полем timesheet_number."
)

TIMESHEET_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "timesheet",
        "schema": {
            "type": "object",
            "properties": {"timesheet_number": {"type": "string"}},
            "required": ["timesheet_number"],
        },
    },
}


# читаем номер табеля с картинки его страницы в финотчёте
def read_timesheet_number(check_dir, blocks):
    # ищем страницу финотчёта, где распознан табель учёта рабочего времени
    timesheet_page = None
    fin_doc = None
    for block in blocks:
        if block.get("doc_type") != "fin_report":
            continue
        if fin_doc is None:
            fin_doc = block.get("doc")
        text = (block.get("text", "") or "").lower()
        if "табель" in text and "учет" in text:
            timesheet_page = block.get("page")
            break

    if timesheet_page is None or fin_doc is None:
        return None

    pdf_path = os.path.join(check_dir, fin_doc)
    if not os.path.exists(pdf_path):
        return None

    image_base64 = render_page_base64(pdf_path, timesheet_page - 1, dpi=250)
    message_content = [
        {"type": "text", "text": TIMESHEET_PROMPT},
        {"type": "image_url", "image_url": {"url": image_base64}},
    ]
    data = {
        "model": VISION_MODEL,
        "messages": [{"role": "user", "content": message_content}],
        "max_tokens": 80,
        "temperature": 0,
        "response_format": TIMESHEET_FORMAT,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    try:
        response = requests.post(llm_url, json=data, timeout=llm_timeout)
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
        return json.loads(answer)["timesheet_number"]
    except (requests.RequestException, KeyError, ValueError) as error:
        print("vision: номер табеля не распознан", error)
        return None
