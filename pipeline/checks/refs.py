import logging
import re
from datetime import date

logger = logging.getLogger(__name__)


def normalize_number(value):
    if value is None:
        return None

    number = str(value).strip().upper()
    number = number.replace("№", "")
    number = number.replace(" ", "")

    return number or None


def parse_reference_date(value):
    if not isinstance(value, str):
        return None

    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        pass

    match = re.fullmatch(
        r"(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})",
        value
    )

    if match is None:
        return None

    day = int(match.group(1))
    month = int(match.group(2))
    year = int(match.group(3))

    if year < 100:
        year += 2000

    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_reference(reference):
    if not isinstance(reference, str):
        return {}

    number_match = re.search(
        r"№\s*([\w/-]+)",
        reference
    )

    date_match = re.search(
        r"\bот\s+(\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2}))\b",
        reference,
        re.IGNORECASE
    )

    number = None
    document_date = None

    if number_match is not None:
        number = normalize_number(number_match.group(1))

    if date_match is not None:
        document_date = parse_reference_date(
            date_match.group(1)
        )

    return {
        "number": number,
        "date": document_date,
        "raw": reference
    }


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
            f"Проверка реквизитов пропущена — "
            f"не найден источник {source_id}"
        )
        return None

    return {
        "src": source_id,
        "doc": source_block.get("doc"),
        "page": source_block.get("page"),
        "quote": quote
    }


def create_document_quote(document):
    parts = []

    if document.get("number"):
        parts.append(f"№ {document.get('number')}")

    if document.get("date"):
        parts.append(f"от {document.get('date')}")

    return " ".join(parts)


def add_reference_finding(
    findings,
    check_name,
    title,
    explanation,
    row,
    reference,
    document,
    blocks
):
    row_source = create_source(
        blocks,
        row.get("src"),
        reference.get("raw")
    )

    document_source = create_source(
        blocks,
        document.get("src"),
        create_document_quote(document)
    )

    # Ошибка должна подтверждаться таблицей и первичкой
    if row_source is None or document_source is None:
        return

    finding = {
        "id": f"{check_name}-{len(findings) + 1}",
        "check": check_name,
        "category": "Реквизиты и ссылки",
        "title": title,
        "explanation": explanation,
        "severity": "medium",
        "confidence": 0.95,
        "manual_review": False,
        "sources": [
            row_source,
            document_source
        ]
    }

    findings.append(finding)


def get_row_references(row, check_name):
    document_refs = row.get("docs") or []
    pages = row.get("pages") or []

    references = []

    if not document_refs or not pages:
        logger.info(
            f"{check_name}: строка {row.get('num')} — "
            "отсутствуют реквизиты или страницы"
        )
        return references

    # Обрабатываем каждую ссылку отдельно
    for document_ref in document_refs:
        reference = parse_reference(document_ref)

        if not reference.get("number") and not reference.get("date"):
            continue

        references.append(reference)

    return references

def find_documents_by_reference(reference, primary_docs):
    matching_documents = []

    reference_number = reference.get("number")
    reference_date = reference.get("date")

    # Для поиска документа на другой странице нужен номер
    if reference_number is None:
        return matching_documents

    for document in primary_docs:
        document_number = normalize_number(
            document.get("number")
        )

        document_date = parse_reference_date(
            document.get("date")
        )

        if document_number != reference_number:
            continue

        # При наличии даты требуем совпадения обоих реквизитов
        if reference_date is not None:
            if document_date != reference_date:
                continue

        matching_documents.append(document)

    return matching_documents


def format_pages(pages):
    page_numbers = []

    for page in pages:
        page_numbers.append(str(page))

    return ", ".join(page_numbers)

def has_document_on_start_page(row, primary_docs):
    pages = row.get("pages") or []

    # Одна страница может обозначать начало группы документов
    if len(pages) != 1:
        return False

    references = get_row_references(row, "ref_page")

    if len(references) < 2:
        return False

    for reference in references:
        documents = find_documents_by_reference(
            reference, primary_docs
        )

        # Бухгалтерская справка может не иметь номера
        reference_text = reference.get("raw", "").lower()

        if reference.get("date") and "бухгалтерская справка" in reference_text:
            for document in primary_docs:
                if (
                    document.get("type") == "accounting_note"
                    and document.get("page") == pages[0]
                    and document.get("date") == reference.get("date")
                ):
                    return True

        for document in documents:
            if document.get("page") == pages[0]:
                return True

    return False

def check_reference_page(
    row,
    reference,
    primary_docs,
    blocks,
    findings
):
    pages = row.get("pages") or []

    matching_documents = find_documents_by_reference(
        reference,
        primary_docs
    )

    if not matching_documents:
        logger.info(
            f"ref_page: строка {row.get('num')} — "
            "документ по реквизитам не найден"
        )
        return

    # Документ может занимать несколько страниц
    for document in matching_documents:
        if document.get("page") in pages:
            return

    if len(matching_documents) != 1:
        logger.info(
            f"ref_page: строка {row.get('num')} — "
            "найдено несколько документов с такими реквизитами"
        )
        return

    document = matching_documents[0]
    actual_page = document.get("page")

    if actual_page is None:
        logger.info(
            f"ref_page: строка {row.get('num')} — "
            "отсутствует фактическая страница документа"
        )
        return

    # Последующие документы могут относиться к одной группе
    if has_document_on_start_page(row, primary_docs):
        if actual_page > pages[0]:
            return

    add_reference_finding(
        findings,
        "ref_page",
        "Неверная ссылка на страницу первичного документа",
        (
            f"Строка {row.get('num')}: "
            f"в финансовом отчёте указаны страницы "
            f"{format_pages(pages)}. "
            f"Документ № {reference.get('number')} "
            f"найден на странице {actual_page}."
        ),
        row,
        reference,
        document,
        blocks
    )


def ref_page(entities, blocks):
    findings = []

    fin_rows = entities.get("fin_rows") or []
    primary_docs = entities.get("primary_docs") or []

    if not fin_rows or not primary_docs:
        logger.info(
            "ref_page: проверка пропущена — "
            "нет строк финансового отчёта или первички"
        )
        return findings

    for row in fin_rows:
        references = get_row_references(row, "ref_page")

        for reference in references:
            check_reference_page(
                row,
                reference,
                primary_docs,
                blocks,
                findings
            )

    return findings


def find_documents_on_pages(row, primary_docs):
    matching_documents = []
    pages = row.get("pages") or []

    for document in primary_docs:
        if document.get("page") in pages:
            matching_documents.append(document)

    return matching_documents


def find_requisites_document(row, reference, primary_docs):
    documents_on_pages = find_documents_on_pages(
        row,
        primary_docs
    )

    matching_documents = []

    reference_number = reference.get("number")
    reference_date = reference.get("date")

    # Для проверки реквизитов нужен хотя бы один совпадающий признак
    for document in documents_on_pages:
        document_number = normalize_number(
            document.get("number")
        )

        document_date = parse_reference_date(
            document.get("date")
        )

        number_matches = (
            reference_number is not None
            and reference_number == document_number
        )

        date_matches = (
            reference_date is not None
            and reference_date == document_date
        )

        if number_matches or date_matches:
            matching_documents.append(document)

    if len(matching_documents) != 1:
        logger.info(
            f"ref_requisites: строка {row.get('num')} — "
            "не удалось однозначно сопоставить документ"
        )
        return None

    return matching_documents[0]


def check_document_number(
    row,
    reference,
    document,
    blocks,
    findings
):
    reference_number = reference.get("number")

    document_number = normalize_number(
        document.get("number")
    )

    if reference_number is None or document_number is None:
        logger.info(
            f"ref_requisites: строка {row.get('num')} — "
            "отсутствует номер для сравнения"
        )
        return

    if reference_number == document_number:
        return

    add_reference_finding(
        findings,
        "ref_requisites",
        "Номер первичного документа не совпадает",
        (
            f"Строка {row.get('num')}: "
            f"в финансовом отчёте указан номер "
            f"{reference_number}, "
            f"в первичном документе — {document_number}."
        ),
        row,
        reference,
        document,
        blocks
    )


def check_document_date(
    row,
    reference,
    document,
    blocks,
    findings
):
    reference_date = reference.get("date")

    document_date = parse_reference_date(
        document.get("date")
    )

    if reference_date is None or document_date is None:
        logger.info(
            f"ref_requisites: строка {row.get('num')} — "
            "отсутствует дата для сравнения"
        )
        return

    if reference_date == document_date:
        return

    add_reference_finding(
        findings,
        "ref_requisites",
        "Дата первичного документа не совпадает",
        (
            f"Строка {row.get('num')}: "
            f"в финансовом отчёте указана дата "
            f"{reference_date}, "
            f"в первичном документе — {document_date}."
        ),
        row,
        reference,
        document,
        blocks
    )


def check_timesheet_reference(row, primary_docs, blocks, findings):
    pages = row.get("pages") or []

    if not pages:
        return

    for document_ref in row.get("docs") or []:
        match = re.search(
            r"табель\s+уч[её]та\s+рабочего\s+времени\s+"
            r"(?:№\s*)?([\w]+-\s*\d+)\s+от\s+"
            r"(\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2}))\b",
            document_ref,
            re.IGNORECASE
        )

        if match is None:
            continue

        reference = {
            "number": normalize_number(match.group(1)),
            "date": parse_reference_date(match.group(2)),
            "raw": match.group(0)
        }

        matching_documents = []

        # Сопоставляем табель по типу, дате и расположению
        for document in primary_docs:
            if document.get("type") != "timesheet":
                continue

            if document.get("date") != reference["date"]:
                continue

            document_page = document.get("page")

            if document_page in pages:
                matching_documents.append(document)
            elif has_document_on_start_page(row, primary_docs):
                if document_page == pages[0] + 1:
                    matching_documents.append(document)

        # Не сравниваем реквизиты при неоднозначном сопоставлении
        if len(matching_documents) != 1:
            continue

        check_document_number(
            row,
            reference,
            matching_documents[0],
            blocks,
            findings
        )


def ref_requisites(entities, blocks):
    findings = []

    fin_rows = entities.get("fin_rows") or []
    primary_docs = entities.get("primary_docs") or []

    if not fin_rows or not primary_docs:
        logger.info(
            "ref_requisites: проверка пропущена — "
            "нет строк финансового отчёта или первички"
        )
        return findings

    for row in fin_rows:
        check_timesheet_reference(
            row,
            primary_docs,
            blocks,
            findings
        )

        references = get_row_references(
            row,
            "ref_requisites"
        )

        for reference in references:
            document = find_requisites_document(
                row,
                reference,
                primary_docs
            )

            if document is None:
                continue

            check_document_number(
                row,
                reference,
                document,
                blocks,
                findings
            )

            check_document_date(
                row,
                reference,
                document,
                blocks,
                findings
            )

    return findings