import logging
import calendar
from datetime import date

logger = logging.getLogger(__name__)

MONTH_NAMES = {
    "январь": 1,
    "января": 1,
    "февраль": 2,
    "февраля": 2,
    "март": 3,
    "марта": 3,
    "апрель": 4,
    "апреля": 4,
    "май": 5,
    "мая": 5,
    "июнь": 6,
    "июня": 6,
    "июль": 7,
    "июля": 7,
    "август": 8,
    "августа": 8,
    "сентябрь": 9,
    "сентября": 9,
    "октябрь": 10,
    "октября": 10,
    "ноябрь": 11,
    "ноября": 11,
    "декабрь": 12,
    "декабря": 12
}


def parse_date(value):
    # Некорректные и неполные даты нельзя сравнивать как точные
    if not isinstance(value, str):
        return None

    if len(value) != 10:
        return None

    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def get_month_period(year, month):
    try:
        last_day = calendar.monthrange(year, month)[1]
        return date(year, month, 1), date(year, month, last_day)
    except ValueError:
        return None


def parse_date_range(value):
    exact_date = parse_date(value)

    if exact_date is not None:
        return exact_date, exact_date

    # Месяц без конкретного дня рассматриваем как интервал
    if not isinstance(value, str):
        return None

    if len(value) != 7 or value[4] != "-":
        return None

    try:
        year = int(value[:4])
        month = int(value[5:])
    except ValueError:
        return None

    return get_month_period(year, month)


def get_report_period(entities):
    period = entities.get("period") or {}

    start_date = parse_date(period.get("from"))
    end_date = parse_date(period.get("to"))

    if start_date is None or end_date is None:
        logger.info(
            "Проверка дат пропущена — "
            "отсутствует корректный отчётный период"
        )
        return None

    if start_date > end_date:
        logger.warning(
            "Проверка дат пропущена — "
            "начало отчётного периода позже окончания"
        )
        return None

    return start_date, end_date


def find_block(blocks, source_id):
    if not source_id:
        return None

    for block in blocks:
        if block.get("id") == source_id:
            return block

    return None


def create_source(blocks, source_id, quote):
    source_block = find_block(blocks, source_id)

    if source_block is None:
        logger.warning(
            f"Проверка дат пропущена — "
            f"не найден источник {source_id}"
        )
        return None

    return {
        "src": source_id,
        "doc": source_block.get("doc"),
        "page": source_block.get("page"),
        "quote": str(quote)
    }


def add_date_finding(
    findings,
    check_name,
    title,
    explanation,
    entity,
    entities,
    blocks,
    quote
):
    period = entities.get("period") or {}

    period_quote = (
        f"{period.get('from')} — {period.get('to')}"
    )

    document_source = create_source(
        blocks,
        entity.get("src"),
        quote
    )

    period_source = create_source(
        blocks,
        period.get("src"),
        period_quote
    )

    # Нарушение должно подтверждаться документом и периодом акта
    if document_source is None or period_source is None:
        return

    finding = {
        "id": f"{check_name}-{len(findings) + 1}",
        "check": check_name,
        "category": "Даты и период",
        "title": title,
        "explanation": explanation,
        "severity": "high",
        "confidence": 0.95,
        "manual_review": False,
        "sources": [
            document_source,
            period_source
        ]
    }

    findings.append(finding)


def check_primary_date(
    document,
    report_period,
    entities,
    blocks,
    findings
):
    document_date = parse_date(document.get("date"))

    if document_date is None:
        logger.info(
            "period_primary: отсутствует корректная "
            f"дата документа {document.get('src')}"
        )
        return

    start_date, end_date = report_period

    if start_date <= document_date <= end_date:
        return

    add_date_finding(
        findings,
        "period_primary",
        "Дата первичного документа вне отчётного периода",
        (
            f"Первичный документ датирован {document_date}, "
            f"отчётный период: {start_date} — {end_date}."
        ),
        document,
        entities,
        blocks,
        document.get("date")
    )


def check_primary_period(
    document,
    report_period,
    entities,
    blocks,
    findings
):
    document_period = document.get("period")

    if not isinstance(document_period, list):
        logger.info(
            "period_primary: отсутствует период "
            f"документа {document.get('src')}"
        )
        return

    if len(document_period) != 2:
        return

    document_start = parse_date(document_period[0])
    document_end = parse_date(document_period[1])

    if document_start is None or document_end is None:
        logger.info(
            "period_primary: не удалось определить "
            f"границы периода {document.get('src')}"
        )
        return

    if document_start > document_end:
        logger.warning(
            "period_primary: некорректный период "
            f"документа {document.get('src')}"
        )
        return

    start_date, end_date = report_period

    if start_date <= document_start and document_end <= end_date:
        return

    add_date_finding(
        findings,
        "period_primary",
        "Период первичного документа вне отчётного периода",
        (
            f"Период первичного документа: "
            f"{document_start} — {document_end}. "
            f"Отчётный период: {start_date} — {end_date}."
        ),
        document,
        entities,
        blocks,
        f"{document_period[0]} — {document_period[1]}"
    )


def period_primary(entities, blocks):
    findings = []

    report_period = get_report_period(entities)

    if report_period is None:
        return findings

    primary_docs = entities.get("primary_docs") or []

    if not primary_docs:
        logger.info(
            "period_primary: нет первичных документов"
        )
        return findings

    report_start, report_end = report_period

    for document in primary_docs:
        document_type = document.get("type")
        text_periods = document.get("text_periods") or []

        # Проверяем явно указанный период документа
        if document.get("period"):
            check_primary_period(
                document,
                report_period,
                entities,
                blocks,
                findings
            )
            continue

        # Проверяем периоды оказания услуг
        if text_periods:
            matching_period = False
            valid_periods = []

            for text_period in text_periods:
                if not isinstance(text_period, list):
                    continue

                if len(text_period) != 2:
                    continue

                start_date = parse_date(text_period[0])
                end_date = parse_date(text_period[1])

                if start_date is None or end_date is None:
                    continue

                if start_date > end_date:
                    continue

                valid_periods.append(text_period)

                if start_date <= report_end and end_date >= report_start:
                    matching_period = True

            if matching_period:
                continue

            # Для платежей учитываем также дату оплаты
            if document_type == "payment_order":
                payment_date = parse_date(document.get("date"))

                if payment_date is None:
                    continue

                if report_start <= payment_date <= report_end:
                    continue

            if valid_periods:
                checked_document = document.copy()
                checked_document["period"] = valid_periods[0]

                check_primary_period(
                    checked_document,
                    report_period,
                    entities,
                    blocks,
                    findings
                )

            continue

        # Дата табеля используется при отсутствии периода
        if document_type == "timesheet":
            check_primary_date(
                document,
                report_period,
                entities,
                blocks,
                findings
            )
            continue

        logger.info(
            "period_primary: отсутствует достоверный период документа %s",
            document.get("src")
        )

    return findings

def parse_invoice_period(period_text, report_period):
    if not isinstance(period_text, str):
        return None

    normalized_text = period_text.lower().strip()

    normalized_period = parse_date_range(normalized_text)

    if normalized_period is not None:
        return normalized_period

    words = normalized_text.split()

    if words and words[0] == "за":
        words = words[1:]

    if not words:
        return None

    month = MONTH_NAMES.get(words[0])

    if month is None:
        return None

    start_date, end_date = report_period

    # Без указанного года используем год акта,
    # только если отчётный период не пересекает границу года
    if len(words) == 1:
        if start_date.year != end_date.year:
            return None

        year = start_date.year

    elif len(words) == 2:
        if not words[1].isdigit():
            return None

        if len(words[1]) != 4:
            return None

        year = int(words[1])

    elif len(words) == 3:
        if words[2] not in ("г.", "года", "год"):
            return None

        if not words[1].isdigit():
            return None

        if len(words[1]) != 4:
            return None

        year = int(words[1])

    else:
        return None

    return get_month_period(year, month)


def check_invoice_date(
    invoice,
    report_period,
    entities,
    blocks,
    findings
):
    invoice_date = parse_date(invoice.get("date"))

    if invoice_date is None:
        logger.info(
            "period_invoice: отсутствует корректная дата счёта"
        )
        return

    start_date, end_date = report_period

    # По ТЗ счёт не должен выставляться до окончания периода
    if invoice_date >= end_date:
        return

    add_date_finding(
        findings,
        "period_invoice",
        "Счёт выставлен до окончания отчётного периода",
        (
            f"Дата счёта: {invoice_date}. "
            f"Окончание отчётного периода: {end_date}."
        ),
        invoice,
        entities,
        blocks,
        invoice.get("date")
    )


def check_invoice_period(
    invoice,
    report_period,
    entities,
    blocks,
    findings
):
    period_text = invoice.get("period_text")

    invoice_period = parse_invoice_period(
        period_text,
        report_period
    )

    if invoice_period is None:
        logger.info(
            "period_invoice: не удалось определить "
            f"период счёта: {period_text}"
        )
        return

    invoice_start, invoice_end = invoice_period
    start_date, end_date = report_period

    if invoice_start == start_date and invoice_end == end_date:
        return

    add_date_finding(
        findings,
        "period_invoice",
        "Период счёта не соответствует периоду акта",
        (
            f"В счёте указан период "
            f"{invoice_start} — {invoice_end}. "
            f"Период акта: {start_date} — {end_date}."
        ),
        invoice,
        entities,
        blocks,
        period_text
    )


def period_invoice(entities, blocks):
    findings = []

    report_period = get_report_period(entities)

    if report_period is None:
        return findings

    invoice = entities.get("invoice") or {}

    if not invoice:
        logger.info("period_invoice: отсутствует счёт")
        return findings

    check_invoice_date(
        invoice,
        report_period,
        entities,
        blocks,
        findings
    )

    check_invoice_period(
        invoice,
        report_period,
        entities,
        blocks,
        findings
    )

    return findings


def period_screens(entities, blocks):
    findings = []

    report_period = get_report_period(entities)

    if report_period is None:
        return findings

    extracted_dates = entities.get("dates") or []

    if not extracted_dates:
        logger.info(
            "period_screens: отсутствуют извлечённые даты"
        )
        return findings

    start_date, end_date = report_period

    for extracted_date in extracted_dates:
        source_id = extracted_date.get("src")
        source_block = find_block(blocks, source_id)

        if source_block is None:
            logger.warning(
                f"period_screens: не найден источник {source_id}"
            )
            continue

        
        # Учитываем отдельные изображения и отсканированные страницы
        if source_block.get("doc_type") != "content_report":
            continue

        if source_block.get("kind") not in ("image_ocr", "scan_ocr"):
            continue

        date_range = parse_date_range(
            extracted_date.get("value")
        )

        if date_range is None:
            logger.info(
                "period_screens: не удалось определить дату "
                f"в источнике {source_id}"
            )
            continue

        screen_start, screen_end = date_range

        # При неполной дате не создаём ошибку,
        # если возможный интервал пересекается с периодом
        if screen_start <= end_date and screen_end >= start_date:
            continue

        add_date_finding(
            findings,
            "period_screens",
            "Дата в содержательном отчёте вне отчётного периода",
            (
                f"В содержательном отчёте указана дата "
                f"{extracted_date.get('value')}. "
                f"Отчётный период: {start_date} — {end_date}."
            ),
            extracted_date,
            entities,
            blocks,
            extracted_date.get("raw") or extracted_date.get("value")
        )

    return findings

import re


# ищем невозможное время с тремя и более цифрами в минутах, например 12:200.
# Две цифры минут не берём: это часто ошибки OCR, а не ошибки в отчёте
def bad_datetime(entities, blocks):
    findings = []

    for block in blocks:
        if block.get("doc_type") != "content_report":
            continue

        block_text = block.get("text", "") or ""

        for match in re.finditer(r"\b(\d{1,2}):(\d{3,})\b", block_text):
            bad_time = match.group(0)

            source = create_source(blocks, block.get("id"), bad_time)
            if source is None:
                continue

            finding = {
                "id": f"bad_datetime-{len(findings) + 1}",
                "check": "bad_datetime",
                "category": "Даты и период",
                "title": "Некорректное время в содержательном отчёте",
                "explanation": (
                    f"В содержательном отчёте указано время {bad_time}. "
                    f"Минуты не могут содержать больше двух цифр."
                ),
                "severity": "medium",
                "confidence": 0.9,
                "manual_review": False,
                "sources": [source]
            }

            findings.append(finding)

    return findings
