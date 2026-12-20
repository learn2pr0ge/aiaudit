import json
import re
import sys
from calendar import monthrange
from pathlib import Path

from pipeline.llm import llm_available
from pipeline.primary_docs import collect_primary_docs, merge_primary_docs
from pipeline.regex_utils import (
    extract_all_dates,
    extract_contract_header,
    extract_counts_mentions,
    extract_invoice_info,
    extract_numbered_headings,
    extract_period_range,
    parse_iso_date,
    parse_number,
)
from pipeline.tables import (
    parse_act_tables,
    parse_calculation_tables,
    parse_fin_tables,
)
from pipeline.tz import extract_tz_items
from pipeline.vision import add_invoice_period, add_vision_dates


# извлекаем фактический период оказания услуг из текста акта
def extract_act_period(blocks):
    for block in blocks:
        if block.get("doc_type") != "act" or block.get("kind") != "text":
            continue
        block_text = block.get("text", "")
        if "оказаны услуги за период" in block_text.lower():
            date_from, date_to = extract_period_range(block_text)
            if date_from and date_to:
                return {"from": date_from, "to": date_to, "src": block["id"]}

    return {"from": None, "to": None, "src": None}


# запасное извлечение периода из пунктов ТЗ (например, сроки проведения выставки)
def extract_period_from_tz(tz_items, contract_date=None):
    for item in tz_items or []:
        title_low = str(item.get("title") or "").lower().replace("ё", "е")
        text = str(item.get("text") or "")
        text_low = text.lower().replace("ё", "е")

        if not any(
            kw in title_low or kw in text_low
            for kw in (
                "сроки проведения",
                "срок проведения",
                "период проведения",
                "сроки оказания",
            )
        ):
            continue

        found_dates = extract_all_dates(text, None, None)
        iso_dates = [
            d["value"] for d in found_dates if d.get("value") and len(d["value"]) == 10
        ]

        if contract_date:
            # отсекаем опечатки прошлых лет в тексте ТЗ (например, 2025 вместо 2026)
            filtered = [d for d in iso_dates if d >= contract_date]
            if filtered:
                iso_dates = filtered

        if len(iso_dates) >= 2:
            return {
                "from": min(iso_dates),
                "to": max(iso_dates),
                "src": item.get("src"),
            }

    return {"from": None, "to": None, "src": None}


# определяем тип первичного документа по ключевым словам на странице
def detect_primary_doc_type(lower_text):
    note_pos = lower_text.find("бухгалтерская справка")

    # Табель: есть слово "табель" и где-то рядом "учёта рабочего времени".
    # В сканах эти слова попадают в разные ячейки таблицы, поэтому
    # не требуем их строго подряд
    timesheet_pos = -1
    if "табель" in lower_text and re.search(
        r"уч[её]та\s+рабочего\s+времени", lower_text
    ):
        timesheet_pos = lower_text.find("табель")

    # Бухсправка часто ссылается на табель внутри текста.
    # Тип документа определяем по тому, чей заголовок идёт раньше
    if note_pos != -1 and timesheet_pos != -1:
        if note_pos < timesheet_pos:
            return "accounting_note"
        return "timesheet"

    if timesheet_pos != -1:
        return "timesheet"
    if note_pos != -1:
        return "accounting_note"
    if "платежное поручение" in lower_text or "платёжное поручение" in lower_text:
        return "payment_order"
    if "счет-фактура" in lower_text or "счёт-фактура" in lower_text:
        return "vat_invoice"
    if "универсальный передаточный" in lower_text or "упд" in lower_text:
        return "upd"
    if (
        "счет на оплату" in lower_text
        or "счёт на оплату" in lower_text
        or "счет-оферта" in lower_text
    ):
        return "invoice"
    if "акт" in lower_text and (
        "сдачи-приемки" in lower_text or "оказанных услуг" in lower_text
    ):
        return "act"
    return "other"


# ищем номер первичного документа строго после знака №, чтобы не цеплять обрывки слов
def extract_primary_doc_number(page_text):
    num_match = re.search(
        r"(?:Счет-фактура|Счёт-фактура|Счет-оферта|Счет\s+на\s+оплату|Счёт\s+на\s+оплату|Счет|Счёт|Акт|Платежное\s+поручение|Платёжное\s+поручение|П/П|Табель|Бухгалтерская\s+справка)[^\n№]{0,30}№\s*([А-ЯA-Z0-9][А-ЯA-Z0-9\-/]*)",
        page_text,
        flags=re.IGNORECASE,
    )
    if num_match:
        return num_match.group(1).strip()

    # В табеле номер часто печатают без знака №: "ТАБЕЛЬ 00ЗК-000003 учета..."
    # Номер содержит буквы и цифры с дефисом, поэтому не спутаем его со словом
    timesheet_match = re.search(
        r"ТАБЕЛЬ\s+([0-9OОСС][0-9A-ZА-Я]*-[0-9A-ZА-Я]+)\s+уч",
        page_text,
        flags=re.IGNORECASE,
    )
    if timesheet_match:
        return timesheet_match.group(1).strip()

    return None


# Извлекаем период с названиями месяцев
def extract_text_period(page_text):
    months = {
        "января": 1,
        "февраля": 2,
        "марта": 3,
        "апреля": 4,
        "мая": 5,
        "июня": 6,
        "июля": 7,
        "августа": 8,
        "сентября": 9,
        "октября": 10,
        "ноября": 11,
        "декабря": 12,
    }

    period_matches = re.findall(
        r"с\s+(\d{1,2})\s+([а-яё]+)\s+"
        r"по\s+(\d{1,2})\s+([а-яё]+)\s+(\d{4})",
        page_text.lower(),
    )

    periods = []

    for period_match in period_matches:
        start_day, start_month, end_day, end_month, year = period_match

        if start_month not in months or end_month not in months:
            continue

        year = int(year)
        start_day = int(start_day)
        end_day = int(end_day)
        start_month = months[start_month]
        end_month = months[end_month]

        if not 1 <= start_day <= monthrange(year, start_month)[1]:
            continue

        if not 1 <= end_day <= monthrange(year, end_month)[1]:
            continue

        start_date = f"{year:04d}-{start_month:02d}-{start_day:02d}"
        end_date = f"{year:04d}-{end_month:02d}-{end_day:02d}"

        if start_date <= end_date:
            periods.append([start_date, end_date])

    # Извлекаем периоды, указанные только названиями месяцев
    month_names = {
        "январь": 1,
        "февраль": 2,
        "март": 3,
        "апрель": 4,
        "май": 5,
        "июнь": 6,
        "июль": 7,
        "август": 8,
        "сентябрь": 9,
        "октябрь": 10,
        "ноябрь": 11,
        "декабрь": 12,
    }

    month_matches = re.findall(
        r"\bза\s+([а-яё]+)"
        r"(?:\s*[-–—]\s*([а-яё]+))?"
        r"\s+(\d{4})",
        page_text.lower(),
    )

    for month_match in month_matches:
        start_month, end_month, year = month_match

        if not end_month:
            end_month = start_month

        if start_month not in month_names or end_month not in month_names:
            continue

        year = int(year)
        start_month = month_names[start_month]
        end_month = month_names[end_month]

        if start_month > end_month:
            continue

        last_day = monthrange(year, end_month)[1]

        start_date = f"{year:04d}-{start_month:02d}-01"
        end_date = f"{year:04d}-{end_month:02d}-{last_day:02d}"

        periods.append([start_date, end_date])

    return periods


# извлекаем период из первичного документа и ставим даты по возрастанию
def extract_primary_doc_period(page_text):
    date_from, date_to = extract_period_range(page_text)
    if date_from and date_to:
        return sorted([date_from, date_to])

    pair_match = re.search(
        r"\b(\d{2}\.\d{2}\.\d{4})\s*[-–—]\s*(\d{2}\.\d{2}\.\d{4})\b",
        page_text,
    )
    if pair_match:
        first_date = parse_iso_date(pair_match.group(1))
        second_date = parse_iso_date(pair_match.group(2))
        if first_date and second_date:
            return sorted([first_date, second_date])

        # В табелях границы периода могут находиться в соседних ячейках
    if detect_primary_doc_type(page_text.lower()) == "timesheet":
        period_match = re.search(
            r"\b(\d{2}\.\d{2}\.\d{4})\s+(\d{2}\.\d{2}\.\d{4})\b", page_text
        )

        if period_match:
            start_date = parse_iso_date(period_match.group(1))
            end_date = parse_iso_date(period_match.group(2))

            if start_date and end_date and start_date < end_date:
                return [start_date, end_date]

    return []


# Определяем дату документа, исключая служебные даты ЭП
def extract_primary_doc_date(page_text):
    document_text = re.split(
        r"Документ подписан и передан|Передан через Диадок",
        page_text,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]

    # Приоритет имеет дата рядом с номером документа
    header_match = re.search(
        r"(?:Сч[её]т(?:-фактура|-оферта|\s+на\s+оплату)?|Акт(?:\s+сдачи[-–]при[её]мки)?|Бухгалтерская\s+справка|Плат[её]жное\s+поручение)"
        r"\s*№\s*[\w/-]+\s+от\s+"
        r"([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{2,4}|\s+[А-Яа-яЁё]+\s+\d{4}))",
        document_text,
        flags=re.IGNORECASE,
    )

    if header_match:
        document_date = parse_iso_date(header_match.group(1))
        if document_date:
            return document_date

    found_dates = extract_all_dates(document_text, None, None)
    unique_dates = []

    # Убираем неполные даты и повторяющиеся значения
    for found_date in found_dates:
        date_value = found_date.get("value")

        if not date_value or len(date_value) != 10:
            continue

        if date_value not in unique_dates:
            unique_dates.append(date_value)

    # Повторяющаяся дата в банковской форме вероятнее относится к платежу
    if detect_primary_doc_type(document_text.lower()) == "payment_order":
        for date_value in unique_dates:
            formatted_date = (
                date_value[8:10] + "." + date_value[5:7] + "." + date_value[:4]
            )

            if document_text.count(formatted_date) >= 2:
                return date_value

    # При наличии более двух уникальных дат выбираем наиболее позднюю
    if len(unique_dates) > 2:
        return max(unique_dates)

    # Сохраняем прежний способ поиска для остальных случаев
    date_match = re.search(
        r"(?:Дата(?:\s+составления)?\s*:?\s*|от\s+)([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{4}|\s+[А-Яа-яЁё]+\s+\d{4}))",
        document_text,
        flags=re.IGNORECASE,
    )

    if date_match:
        return parse_iso_date(date_match.group(1))

    return None


# собираем весь текст блока: обычный текст и ячейки таблицы.
# Сканы табеля и справки распознаются в таблицы, их текст лежит в rows,
# поэтому без ячеек страница получалась пустой
def get_block_text(block):
    block_text = block.get("text", "")
    if block_text:
        return block_text

    if block.get("kind") != "table":
        return ""

    # Каждую ячейку выводим с новой строки. Иначе соседние числа в строке
    # таблицы слипаются и regex сумм/дат захватывает лишнее
    cell_parts = []
    for row in block.get("rows", []):
        for cell in row:
            if cell:
                cell_parts.append(cell)
    return "\n".join(cell_parts)


# собираем весь текст одной страницы финотчёта, включая ячейки таблиц
def collect_full_page_text(blocks, page_num):
    parts = []
    for block in blocks:
        if block.get("doc_type") != "fin_report":
            continue
        if block.get("page") != page_num:
            continue
        block_text = get_block_text(block)
        if block_text:
            parts.append(block_text)
    return "\n".join(parts)


# В счёте-фактуре итог стоит в строке "Всего к оплате" и это последнее
# денежное число после неё. Сумма бывает на второй странице счёта-фактуры
def extract_vat_invoice_sum(full_text):
    marker = re.search(r"Всего\s+к\s+оплате", full_text, flags=re.IGNORECASE)
    if marker is None:
        return None

    tail_text = full_text[marker.end() :]
    money_values = re.findall(r"\d[\d\s\u00a0]*,\d{2}", tail_text)
    if not money_values:
        return None

    # последнее число в строке итога — это стоимость с налогом
    return parse_number(money_values[-1])


# ищем сумму счёта-фактуры и возвращаем её вместе со страницей и блоком,
# где она реально напечатана. Сумма "Всего к оплате" часто на второй
# странице счёта-фактуры, и подсвечивать нужно именно её, а не заголовок
def find_vat_invoice_sum_source(blocks, start_page):
    for page_num in (start_page, start_page + 1):
        for block in blocks:
            if block.get("doc_type") != "fin_report":
                continue
            if block.get("page") != page_num:
                continue
            block_text = get_block_text(block)
            if not block_text:
                continue
            found_sum = extract_vat_invoice_sum(block_text)
            if found_sum is not None:
                return found_sum, page_num, block.get("id")
    return None, None, None


# выбираем блок страницы, в котором напечатан номер документа, чтобы рамка
# указывала на реквизиты, а не на случайный первый блок страницы
def find_number_source(page_blocks):
    for block in page_blocks:
        block_text = get_block_text(block)
        if not block_text:
            continue
        if re.search(r"№\s*[\wА-Яа-я]", block_text):
            return block.get("id")
    # запасной вариант: первый текстовый блок, а не таблица-шапка
    for block in page_blocks:
        if block.get("kind") == "text" and block.get("text"):
            return block.get("id")
    return page_blocks[0]["id"]


# собираем реквизиты первичных документов со страниц 3+ финансового отчета
def extract_primary_docs(blocks):
    blocks_by_page: dict[int, list[dict]] = {}
    for block in blocks:
        if block.get("doc_type") == "fin_report" and block.get("page", 1) >= 3:
            page_num = block["page"]
            if page_num not in blocks_by_page:
                blocks_by_page[page_num] = []
            blocks_by_page[page_num].append(block)

    primary_docs = []
    for page_num in sorted(blocks_by_page.keys()):
        page_blocks = blocks_by_page[page_num]

        # Сначала берём обычный текст страницы
        text_parts = []
        for block in page_blocks:
            block_text = block.get("text", "")
            if block_text:
                text_parts.append(block_text)

        # Если текста почти нет, страница — скан-таблица (табель, справка),
        # и весь текст лежит в ячейках таблицы. Тогда добираем его оттуда
        full_text = "\n".join(text_parts)
        if len(full_text.strip()) < 40:
            table_parts = []
            for block in page_blocks:
                table_text = get_block_text(block)
                if table_text:
                    table_parts.append(table_text)
            full_text = "\n".join(table_parts)

        lower_text = full_text.lower()
        # рамку ставим на блок с номером документа, а не на первый блок страницы
        first_src = find_number_source(page_blocks)

        doc_type = detect_primary_doc_type(lower_text)
        doc_number = extract_primary_doc_number(full_text)
        period_list = extract_primary_doc_period(full_text)
        text_periods = extract_text_period(full_text)

        doc_date = extract_primary_doc_date(full_text)

        doc_sum = None
        # страница и блок, где напечатана сумма: для суммовых замечаний
        # подсветить нужно именно место суммы, а не заголовок документа
        sum_page = page_num
        sum_src = first_src
        sum_match = re.search(
            r"(?:Сумма|Итого|принята\s+сумма\s+в\s+размере)\s*:?\s*([\d\s]+[.,\-]\d{2})",
            full_text,
            flags=re.IGNORECASE,
        )
        if sum_match:
            doc_sum = parse_number(sum_match.group(1))

        # У счёта-фактуры итог стоит в строке "Всего к оплате".
        # Эта строка часто на второй странице, поэтому ищем по страницам
        # и запоминаем, где сумма реально напечатана
        if doc_type == "vat_invoice":
            vat_sum, vat_page, vat_src = find_vat_invoice_sum_source(blocks, page_num)
            if vat_sum is not None:
                doc_sum = vat_sum
                sum_page = vat_page
                sum_src = vat_src

        primary_docs.append(
            {
                "type": doc_type,
                "number": doc_number,
                "date": doc_date,
                "period": period_list,
                "text_periods": text_periods,
                "sum": doc_sum,
                "sum_page": sum_page,
                "sum_src": sum_src,
                "page": page_num,
                "src": first_src,
            }
        )

    return primary_docs


# извлекаем заголовки разделов, все даты и счетчики рассылок из содержательного отчета
def extract_content_report_data(blocks):
    headings = []
    all_dates = []
    all_counts = []

    for block in blocks:
        if block.get("doc_type") != "content_report":
            continue
        block_text = block.get("text", "")
        page_num = block.get("page", 1)
        block_src = block["id"]

        found_dates = extract_all_dates(block_text, page_num, block_src)
        all_dates.extend(found_dates)

        found_counts = extract_counts_mentions(block_text)
        for count_item in found_counts:
            count_item["page"] = page_num
            count_item["src"] = block_src
            all_counts.append(count_item)

        found_headings = extract_numbered_headings(block_text)
        for heading_item in found_headings:
            if len(heading_item["title"]) < 140:
                headings.append(
                    {
                        "num": heading_item["num"],
                        "title": heading_item["title"],
                        "page": page_num,
                        "src": block_src,
                    }
                )

    return headings, all_dates, all_counts


# собираем все извлеченные факты в единый entities.json
def extract_check(check_dir):
    blocks_path = check_dir / "blocks.json"
    blocks_raw = blocks_path.read_text(encoding="utf-8")
    blocks = json.loads(blocks_raw)

    contract_info = extract_contract_header(blocks)
    period_info = extract_act_period(blocks)
    tz_items = extract_tz_items(blocks)
    if not period_info.get("from") or not period_info.get("to"):
        tz_period = extract_period_from_tz(tz_items, contract_info.get("date"))
        if tz_period.get("from") and tz_period.get("to"):
            period_info = tz_period
    calc_rows, calc_total = parse_calculation_tables(blocks)
    act_rows, act_totals = parse_act_tables(blocks)
    invoice_info = extract_invoice_info(blocks)
    fin_rows, fin_totals = parse_fin_tables(blocks)
    primary_docs = extract_primary_docs(blocks)
    report_headings, report_dates, report_counts = extract_content_report_data(blocks)

    entities = {
        "contract": contract_info,
        "period": period_info,
        "tz_items": tz_items,
        "calc_rows": calc_rows,
        "calc_total": calc_total,
        "act_rows": act_rows,
        "act_totals": act_totals,
        "invoice": invoice_info,
        "fin_rows": fin_rows,
        "fin_totals": fin_totals,
        "primary_docs": primary_docs,
        "report_headings": report_headings,
        "dates": report_dates,
        "report_counts": report_counts,
    }
    llm_docs = collect_primary_docs(entities, blocks)
    entities["primary_docs"] = merge_primary_docs(primary_docs, llm_docs)

    # Модель по картинке читает периоды на скриншотах содержательного отчёта
    # и в таблице счёта, которые Tesseract не распознаёт. Только с LLM
    if llm_available():
        entities = add_vision_dates(str(check_dir), entities, blocks)
        entities = add_invoice_period(str(check_dir), entities, blocks)

    entities_path = check_dir / "entities.json"
    entities_json = json.dumps(entities, ensure_ascii=False, indent=2)
    entities_path.write_text(entities_json, encoding="utf-8")
    return entities_path


if __name__ == "__main__":
    upload_folder = Path(sys.argv[1])
    result_path = extract_check(upload_folder)
    print(f"Сущности сохранены в {result_path}")
