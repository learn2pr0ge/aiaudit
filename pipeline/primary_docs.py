import re

from pipeline.llm import extract_fields, llm_available

DOC_TYPES = [
    "invoice",
    "act",
    "timesheet",
    "accounting_note",
    "payment_order",
    "vat_invoice",
]

FIELDS = {
    "doc_type": "тип документа, одно из: invoice (счёт), act (акт), timesheet (табель), "
    "accounting_note (бухгалтерская справка), payment_order (платёжное поручение), "
    "vat_invoice (счёт-фактура или УПД)",
    "number": "номер документа без знака №",
    "date": "дата документа в формате ДД.ММ.ГГГГ, не период",
    "period": "период, за который документ, например 01.10.2025 - 31.10.2025 или октябрь 2025",
    "total": "итоговая сумма с НДС, всего к оплате, только число",
}

MONTHS = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "ма": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}

DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

# приведение даты к нормальному виду


def to_iso_date(text):
    if not text:
        return None
    match = re.search(r"(\d{2})-(\d{2})-(\d{4})", text)
    if not match:
        return None
    return match.group(3) + "-" + match.group(2) + "-" + match.group(1)


# функция привода диапазона дат к нормальному виду
def month_period(month_text, year):
    month_number = None
    for stem in MONTHS:
        if month_text.startswith(stem) and stem != "ма":
            month_number = MONTHS[stem]

    if month_number is None and month_text.startswith("ма"):
        month_number = 5
    if month_number is None:
        return None

    last_day = DAYS_IN_MONTH[month_number - 1]
    if month_number == 2 and year % 4 == 0:
        last_day = 29
    month_str = str(month_number).zfill(2)
    return [
        str(year) + "-" + month_str + "-01",
        str(year) + "-" + month_str + "-" + str(last_day),
    ]


def to_period(text):
    if not text:
        return None
    text = text.lower()

    dates = re.findall(r"\d{2}\.\d{2}\.\d{4}", text)
    if len(dates) >= 2:
        return [to_iso_date(dates[0]), to_iso_date(dates[1])]

    match = re.search(r"([а-я]+)\s+(\d{4})", text)
    if match:
        return month_period(match.group(1), int(match.group(2)))
    return None


# замена затяпой на точку


def to_sum(text):
    # "612 816,94" -> 612816.94
    if not text:
        return None
    clean = (text or "").replace(" ", "").replace("\u00a0", "").replace(",", ".")
    match = re.search(r"\d+(\.\d+)?", clean)
    if not match:
        return None
    return float(match.group(0))


# функция запроса к LLM


def extract_primary_doc(page_text, page, src):
    # тут идёт запрос к Qwen через llm.py
    fields = extract_fields(page_text, FIELDS)

    # если LLM ответила не из списка, тип неизвестен
    doc_type = fields.get("doc_type")
    if doc_type not in DOC_TYPES:
        doc_type = None

    return {
        "type": doc_type,
        "number": fields.get("number"),
        "date": to_iso_date(fields.get("date")),
        "period": to_period(fields.get("period")),
        "sum": to_sum(fields.get("total")),
        "page": page,
        "src": src,
    }


# берём текст блока, а у таблиц склеиваем ячейки:
# сканы табеля и справки попадают в таблицы, их текст лежит в rows
def block_text_with_table(block):
    if block.get("text"):
        return block["text"]

    if block.get("kind") != "table":
        return ""

    cell_parts = []
    for row in block.get("rows", []):
        for cell in row:
            if cell:
                cell_parts.append(cell)
    return "\n".join(cell_parts)


def get_page_text(blocks, page):
    # склеиваем текст одной страницы финотчёта
    text_parts = []
    table_parts = []
    first_src = None

    for block in blocks:
        if block["doc_type"] != "fin_report" or block["page"] != page:
            continue
        if first_src is None:
            first_src = block["id"]
        if block.get("text"):
            text_parts.append(block["text"])
        else:
            table_text = block_text_with_table(block)
            if table_text:
                table_parts.append(table_text)

    page_text = "\n".join(text_parts)

    # Если обычного текста почти нет, страница — скан-таблица,
    # берём текст из ячеек таблицы
    if len(page_text.strip()) < 40:
        page_text = "\n".join(table_parts)

    return page_text, first_src


def get_primary_pages(entities, blocks):
    # страницы первички берём из колонки «стр. отчёта» в финтаблице
    pages = []
    for row in entities.get("fin_rows", []):
        for page in row.get("pages", []):
            if page not in pages:
                pages.append(page)

    # если таблица не разобралась, берём все страницы финотчёта без таблиц
    if not pages:
        table_pages = []
        for block in blocks:
            if block["doc_type"] == "fin_report" and block["kind"] == "table":
                table_pages.append(block["page"])
        for block in blocks:
            if block["doc_type"] != "fin_report":
                continue
            if block["page"] == 1 or block["page"] in table_pages:
                continue  # первая страница - титул
            if block["page"] not in pages:
                pages.append(block["page"])

    pages.sort()
    return pages


def find_doc_by_page(docs, page):
    for doc in docs:
        if doc.get("page") == page:
            return doc
    return None


def merge_primary_docs(regex_docs, llm_docs):
    # Регулярки точнее для номеров и дат, поэтому их значения главнее.
    # LLM только дополняет пустые поля и страницы, которые регулярки не нашли
    merged = []
    for doc in regex_docs:
        merged.append(doc)

    for llm_doc in llm_docs:
        regex_doc = find_doc_by_page(merged, llm_doc["page"])
        if regex_doc is None:
            merged.append(llm_doc)
            continue
        for field in ["type", "number", "date", "period", "sum", "src"]:
            if regex_doc.get(field) is None and llm_doc.get(field) is not None:
                regex_doc[field] = llm_doc[field]

    return merged


def collect_primary_docs(entities, blocks):
    if not llm_available():
        print("primary_docs: LLM недоступна, первичку не разбираем")
        return []

    primary_docs = []
    for page in get_primary_pages(entities, blocks):
        page_text, src = get_page_text(blocks, page)
        if len(page_text) < 30:
            continue  # пустая страница или OCR ничего не прочитал
        print("primary_docs: страница", page)
        primary_docs.append(extract_primary_doc(page_text, page, src))
    return primary_docs
