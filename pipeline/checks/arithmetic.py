from datetime import datetime
import logging
import re

from pipeline.regex_utils import parse_number

logger = logging.getLogger(__name__)

ARITHMETIC_TOLERANCE = 1.0

def find_block(blocks, source_id):
    for block in blocks:
        if block.get("id") == source_id:
            return block

    return None

def check_row(row, values, blocks, title, finding_number):
    quantity = values.get("qty")
    price = values.get("price")
    actual_sum = values.get("sum")

    # Без всех трёх значений проверить расчёт невозможно
    if quantity is None or price is None or actual_sum is None:
        logger.info(
            f"arith_row: проверка позиции {row.get('num')} "
            f"пропущена — отсутствует количество, цена или сумма. "
            f"Источник: {row.get('src')}"
        )
        return None

    expected_sum = quantity * price
    difference = abs(expected_sum - actual_sum)

    # Незначительные расхождения могут возникать при округлении
    if difference <= ARITHMETIC_TOLERANCE:
        return None

    source_id = row.get("src")
    source_block = find_block(blocks, source_id)

    # Без подтверждающего источника замечание не создаём
    if source_block is None:
        logger.warning(
            f"arith_row: проверка позиции {row.get('num')} "
            f"пропущена — не найден источник {source_id}"
        )
        return None

    row_source = {
        "src": source_id,
        "doc": source_block.get("doc"),
        "page": source_block.get("page"),
        "quote": str(actual_sum)
    }
    # подсвечиваем конкретную строку таблицы, если есть её рамка
    if row.get("bbox"):
        row_source["bbox"] = row.get("bbox")

    finding = {
        "id": f"arith_row-{finding_number}",
        "check": "arith_row",
        "category": "Расчёты",
        "title": title,
        "explanation": (
            f"Позиция {row.get('name')}: "
            f"{quantity} × {price} = {expected_sum}, "
            f"указано {actual_sum}. "
            f"Разница составляет {difference} руб."
        ),
        "severity": "high",
        "confidence": 1.0,
        "manual_review": False,
        "sources": [row_source]
    }

    return finding



def arith_row(entities, blocks):
    findings = []
    
    calc_rows = entities.get("calc_rows") or []
    act_rows = entities.get("act_rows") or []

    # Без извлечённых строк арифметику проверить невозможно
    if not calc_rows:
        logger.info(
            "arith_row: проверка калькуляции пропущена — нет строк"
        )

    if not act_rows:
        logger.info(
            "arith_row: проверка акта пропущена — нет строк"
        )

    for row in calc_rows:
        finding = check_row(
            row,
            row,
            blocks,
            "Ошибка расчёта стоимости в калькуляции",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)
            

    for row in act_rows:
        plan = row.get("plan") or {}
        fact = row.get("fact") or {}

        finding = check_row(
            row,
            plan,
            blocks,
            "Ошибка расчёта плановой стоимости в акте",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)

        finding = check_row(
            row,
            fact,
            blocks,
            "Ошибка расчёта фактической стоимости в акте",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)
            
    return findings

def calculate_total(rows, field_name, section=None):
    if not rows:
        return None

    calculated_total = 0.0
    filled_rows = 0

    for row in rows:
        values = row

        if section is not None:
            values = row.get(section) or {}

        amount = values.get(field_name)

        # Полностью пустые фактические позиции пропускаем
        if section == "fact" and field_name == "sum":
            if (
                values.get("qty") is None
                and values.get("price") is None
                and amount is None
            ):
                continue

        # Частично извлечённые данные не позволяют проверить итог
        if amount is None:
            return None

        calculated_total += amount
        filled_rows += 1

    # Без заполненных строк итог проверить невозможно
    if filled_rows == 0:
        return None

    return calculated_total


def check_total(rows, field_name, totals, total_field,
                blocks, title, finding_number, section=None):

    calculated_total = calculate_total(
        rows, field_name, section
    )

    actual_total = totals.get(total_field)

    # Без полной суммы строк и указанного итога сравнение невозможно
    if calculated_total is None:
        logger.info(
            f"arith_total: {title} — проверка пропущена, "
            "отсутствуют строки или суммы отдельных строк"
        )
        return None

    if actual_total is None:
        logger.info(
            f"arith_total: {title} — проверка пропущена, "
            "отсутствует итоговая сумма"
        )
        return None
    
    # Фактический итог акта учитывает неподтверждённые расходы
    if section == "fact" and total_field == "fact":
        unconfirmed = totals.get("unconfirmed")

        if unconfirmed is not None:
            calculated_total -= unconfirmed

    difference = abs(calculated_total - actual_total)

    # Незначительные расхождения могут возникать при округлении
    if difference <= ARITHMETIC_TOLERANCE:
        return None

    source_id = totals.get("src")
    source_block = find_block(blocks, source_id)

    # Без подтверждающего источника замечание не создаём
    if source_block is None:
        logger.warning(
            f"arith_total: {title} — проверка пропущена, "
            f"не найден источник итога {source_id}"
        )
        return None

    sources = [
        {
            "src": source_id,
            "doc": source_block.get("doc"),
            "page": source_block.get("page"),
            "quote": str(actual_total)
        }
    ]

    used_sources = [source_id]

    # Добавляем источники строк, участвующих в расчёте
    for row in rows:
        row_source_id = row.get("src")
        row_block = find_block(blocks, row_source_id)

        if row_block is None:
            logger.warning(
                f"arith_total: {title} — проверка пропущена, "
                f"не найден источник строки {row_source_id}"
            )
            return None

        # Один блок может содержать несколько строк таблицы
        if row_source_id in used_sources:
            continue

        sources.append({
            "src": row_source_id,
            "doc": row_block.get("doc"),
            "page": row_block.get("page"),
            "quote": ""
        })

        used_sources.append(row_source_id)

    finding = {
        "id": f"arith_total-{finding_number}",
        "check": "arith_total",
        "category": "Расчёты",
        "title": title,
        "explanation": (
            f"Сумма строк составляет {calculated_total:.2f} руб., "
            f"указанный итог — {actual_total:.2f} руб. "
            f"Расхождение составляет {difference:.2f} руб."
        ),
        "severity": "high",
        "confidence": 1.0,
        "manual_review": False,
        "sources": sources
    }

    return finding

def arith_total(entities, blocks):
    findings = []

    calc_rows = entities.get("calc_rows") or []
    calc_total = entities.get("calc_total") or {}

    act_rows = entities.get("act_rows") or []
    act_totals = entities.get("act_totals") or {}

    fin_rows = entities.get("fin_rows") or []
    fin_totals = entities.get("fin_totals") or {}

    # Проверяем итог калькуляции
    finding = check_total(
        calc_rows,
        "sum",
        calc_total,
        "sum",
        blocks,
        "Ошибка итоговой суммы калькуляции",
        len(findings) + 1
    )

    if finding is not None:
        findings.append(finding)

    # Проверяем плановый итог акта
    finding = check_total(
        act_rows,
        "sum",
        act_totals,
        "plan",
        blocks,
        "Ошибка плановой итоговой суммы акта",
        len(findings) + 1,
        "plan"
    )

    if finding is not None:
        findings.append(finding)

    # Проверяем фактический итог акта
    finding = check_total(
        act_rows,
        "sum",
        act_totals,
        "fact",
        blocks,
        "Ошибка фактической итоговой суммы акта",
        len(findings) + 1,
        "fact"
    )

    if finding is not None:
        findings.append(finding)

    # Итоги финотчёта сверяем только если таблица разобрана полностью.
    # Иначе сумма неполная и сравнение с итогом даст ложное замечание
    if fin_totals.get("complete"):
        finding = check_total(
            fin_rows,
            "calc_sum",
            fin_totals,
            "calc_sum",
            blocks,
            "Ошибка планового итога финансового отчёта",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)

        finding = check_total(
            fin_rows,
            "fact_sum",
            fin_totals,
            "fact_sum",
            blocks,
            "Ошибка фактического итога финансового отчёта",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)
    else:
        logger.info(
            "arith_total: итоги финотчёта пропущены — "
            "финансовая таблица разобрана не полностью"
        )

    return findings

def find_primary_document(row, primary_docs):
    document_refs = row.get("docs") or []
    pages = row.get("pages") or []

    if not document_refs or not pages:
        logger.info(
            f"sum_vs_primary: строка {row.get('num')} — "
            "отсутствуют реквизиты или страницы"
        )
        return None

    selected_reference = None

    if len(document_refs) == 1:
        selected_reference = document_refs[0]
    else:
        invoice_references = []

        # Не складываем документы одной хозяйственной операции
        for reference in document_refs:
            normalized_reference = reference.lower()
            normalized_reference = normalized_reference.replace("ё", "е")

            if (
                "счет-фактура" in normalized_reference
                or "с\\ф" in normalized_reference
                or "с/ф" in normalized_reference
            ):
                invoice_references.append(reference)

        # При нескольких счетах-фактурах сумма неоднозначна
        if len(invoice_references) != 1:
            logger.info(
                f"sum_vs_primary: строка {row.get('num')} — "
                "невозможно однозначно выбрать первичный документ"
            )
            return None

        selected_reference = invoice_references[0]

    # Извлекаем именно номер документа, а не числа из даты
    number_matches = re.findall(
        r"№\s*([\w/-]+)",
        selected_reference
    )

    if len(number_matches) != 1:
        return None

    reference_number = number_matches[0].upper()

    matching_documents = []

    for document in primary_docs:
        number = document.get("number")

        if not number:
            continue

        if str(number).strip().upper() == reference_number:
            matching_documents.append(document)

    if len(matching_documents) != 1:
        logger.info(
            f"sum_vs_primary: строка {row.get('num')} — "
            "первичный документ не найден или неоднозначен"
        )
        return None

    primary_document = matching_documents[0]

    # При нескольких ссылках проверяем тип выбранного документа
    if len(document_refs) > 1:
        if primary_document.get("type") != "vat_invoice":
            return None
        
        
# Проверяем дату, чтобы не сопоставить разные документы
    reference_date_match = re.search(
        r"\bот\s+(\d{1,2}\.\d{1,2}\.\d{4}|\d{1,2}\.\d{1,2}\.\d{2})\b",
        selected_reference
    )

    if reference_date_match:
        reference_date = reference_date_match.group(1)

        date_format = "%d.%m.%Y"

        if len(reference_date.split(".")[-1]) == 2:
            date_format = "%d.%m.%y"

        try:
            reference_date = datetime.strptime(
                reference_date, date_format
            ).date().isoformat()
        except ValueError:
            return None

        if primary_document.get("date") != reference_date:
            logger.info(
                f"sum_vs_primary: строка {row.get('num')} — "
                "дата первичного документа не совпадает"
            )
            return None

    return primary_document

def sum_vs_primary(entities, blocks):
    findings = []

    fin_rows = entities.get("fin_rows") or []
    primary_docs = entities.get("primary_docs") or []
    
    if not fin_rows:
        logger.info(
            "sum_vs_primary: проверка пропущена — "
            "нет строк финансового отчёта"
        )
        return findings

    if not primary_docs:
        logger.info(
            "sum_vs_primary: проверка пропущена — "
            "нет первичных документов"
        )
        return findings

    for row in fin_rows:
        fact_sum = row.get("fact_sum")

        if fact_sum is None:
            logger.info(
                f"sum_vs_primary: строка {row.get('num')} — "
                "отсутствует фактическая сумма"
            )
            continue

        primary_document = find_primary_document(
            row, primary_docs
        )

        if primary_document is None:
            continue

        primary_sum = primary_document.get("sum")

        if primary_sum is None:
            logger.info(
                f"sum_vs_primary: строка {row.get('num')} — "
                "отсутствует сумма первичного документа"
            )
            continue

        # Детализация может содержать расходы за разные периоды
        if primary_document.get("items"):
            logger.info(
                f"sum_vs_primary: строка {row.get('num')} — "
                "сопоставление документов с детализацией "
                "пока не поддерживается"
            )
            continue

        difference = abs(fact_sum - primary_sum)

        if difference <= ARITHMETIC_TOLERANCE:
            continue

        row_source_id = row.get("src")
        # сумму первичного документа подсвечиваем там, где она напечатана
        primary_source_id = primary_document.get("sum_src") or primary_document.get("src")
        primary_source_page = primary_document.get("sum_page") or primary_document.get("page")

        row_block = find_block(blocks, row_source_id)
        primary_block = find_block(blocks, primary_source_id)

        # Замечание должно подтверждаться обоими документами
        if row_block is None or primary_block is None:
            logger.warning(
                f"sum_vs_primary: строка {row.get('num')} — "
                "не найдены необходимые подтверждающие источники. "
                f"Финотчёт: {row_source_id}, "
                f"первичный документ: {primary_source_id}"
            )
            continue

        row_source = {
            "src": row_source_id,
            "doc": row_block.get("doc"),
            "page": row_block.get("page"),
            "quote": str(fact_sum)
        }
        # если у строки финтаблицы есть своя рамка, подсветим именно строку
        if row.get("bbox"):
            row_source["bbox"] = row.get("bbox")

        finding = {
            "id": f"sum_vs_primary-{len(findings) + 1}",
            "check": "sum_vs_primary",
            "category": "Расчёты",
            "title": (
                "Сумма финансового отчёта не совпадает "
                "с первичным документом"
            ),
            "explanation": (
                f"Строка {row.get('num')}: "
                f"{row.get('name')}. "
                f"В финансовом отчёте указано {fact_sum:.2f} руб., "
                f"в первичном документе "
                f"№ {primary_document.get('number')} — "
                f"{primary_sum:.2f} руб. "
                f"Расхождение составляет {difference:.2f} руб."
            ),
            "severity": "high",
            "confidence": 0.95,
            "manual_review": False,
            "sources": [
                row_source,
                {
                    "src": primary_source_id,
                    "doc": primary_block.get("doc"),
                    "page": primary_source_page,
                    "quote": str(primary_sum)
                }
            ]
        }

        findings.append(finding)

    return findings

def sum_cross_doc(entities, blocks):
    findings = []

    invoice = entities.get("invoice") or {}
    act_totals = entities.get("act_totals") or {}

    invoice_sum = invoice.get("sum")
    act_sum = act_totals.get("fact")

    # Без обеих итоговых сумм сравнение невозможно
    if invoice_sum is None or act_sum is None:
        logger.info(
            "sum_cross_doc: отсутствует сумма счёта или акта"
        )
        return findings

    difference = abs(invoice_sum - act_sum)

    if difference <= ARITHMETIC_TOLERANCE:
        return findings

    invoice_source_id = invoice.get("src")
    act_source_id = act_totals.get("src")

    invoice_block = find_block(blocks, invoice_source_id)
    act_block = find_block(blocks, act_source_id)

    # Расхождение должно подтверждаться обоими документами
    if invoice_block is None or act_block is None:
        logger.warning(
            "sum_cross_doc: не найдены подтверждающие источники"
        )
        return findings

    finding = {
        "id": "sum_cross_doc-1",
        "check": "sum_cross_doc",
        "category": "Расчёты",
        "title": "Сумма счёта не совпадает с итогом акта",
        "explanation": (
            f"В счёте указано {invoice_sum:.2f} руб., "
            f"в акте — {act_sum:.2f} руб. "
            f"Расхождение составляет {difference:.2f} руб."
        ),
        "severity": "high",
        "confidence": 0.95,
        "manual_review": False,
        "sources": [
            {
                "src": invoice_source_id,
                "doc": invoice_block.get("doc"),
                "page": invoice_block.get("page"),
                "quote": str(invoice_sum)
            },
            {
                "src": act_source_id,
                "doc": act_block.get("doc"),
                "page": act_block.get("page"),
                "quote": str(act_sum)
            }
        ]
    }

    findings.append(finding)

    return findings


# ищем таблицу расчёта стоимости ФОТ и берём из неё итог с НДС.
# По этому расчёту проверяем суммы строк финтаблицы, оплаченных по ФОТ
def find_fot_calc(blocks):
    for block in blocks:
        if block.get("doc_type") != "fin_report" or block.get("kind") != "table":
            continue

        rows = block.get("rows", [])
        flat_text = ""
        for row in rows:
            for cell in row:
                if cell:
                    flat_text = flat_text + " " + cell.lower()

        if "фот сотрудников" not in flat_text:
            continue

        # берём строку с итоговой стоимостью с НДС
        for row in rows:
            cells = []
            for cell in row:
                if cell:
                    cells.append(cell)
            line = " ".join(cells).lower()
            if "с ндс" in line:
                for cell in cells:
                    value = parse_number(cell)
                    if value is not None and value > 1000:
                        return value, block.get("page"), block.get("id")

    return None, None, None


# суммируем фактические затраты строк, оплаченных по бухсправке (ФОТ),
# и сверяем с итогом расчёта стоимости ФОТ. Так ловим завышенные суммы
def sum_vs_calc_note(entities, blocks):
    findings = []

    fin_rows = entities.get("fin_rows") or []
    if not fin_rows:
        return findings

    calc_sum, calc_page, calc_src = find_fot_calc(blocks)
    if calc_sum is None:
        logger.info("sum_vs_calc_note: расчёт стоимости ФОТ не найден")
        return findings

    note_rows_sum = 0.0
    row_sources = []
    for row in fin_rows:
        docs_text = " ".join(row.get("docs") or []).lower()
        fact_sum = row.get("fact_sum")

        if "справка" not in docs_text:
            continue
        if fact_sum is None:
            logger.info(
                f"sum_vs_calc_note: строка {row.get('num')} — нет факт. суммы"
            )
            return findings

        note_rows_sum = note_rows_sum + fact_sum
        row_sources.append(row.get("src"))

    if not row_sources:
        return findings

    difference = abs(note_rows_sum - calc_sum)
    if difference <= ARITHMETIC_TOLERANCE:
        return findings

    row_block = find_block(blocks, row_sources[0])
    calc_block = find_block(blocks, calc_src)

    if row_block is None or calc_block is None:
        logger.warning("sum_vs_calc_note: не найдены подтверждающие источники")
        return findings

    finding = {
        "id": "sum_vs_calc_note-1",
        "check": "arith_total",
        "category": "Расчёты",
        "title": "Сумма строк по ФОТ не совпадает с расчётом стоимости",
        "explanation": (
            f"Сумма фактических затрат по строкам, оплаченным по бухсправке, "
            f"составляет {note_rows_sum:.2f} руб., а расчёт стоимости ФОТ "
            f"на странице {calc_page} даёт {calc_sum:.2f} руб. "
            f"Расхождение составляет {difference:.2f} руб."
        ),
        "severity": "high",
        "confidence": 0.9,
        "manual_review": False,
        "sources": [
            {
                "src": row_sources[0],
                "doc": row_block.get("doc"),
                "page": row_block.get("page"),
                "quote": str(note_rows_sum)
            },
            {
                "src": calc_src,
                "doc": calc_block.get("doc"),
                "page": calc_block.get("page"),
                "quote": str(calc_sum)
            }
        ]
    }

    findings.append(finding)
    return findings


# В пояснительной записке указана стоимость сервиса. Она должна совпадать
# с суммой счёта-фактуры. В Договоре 1 записка показывает 176 716,94 вместо 180 000
def find_explanatory_sum(blocks):
    for block in blocks:
        if block.get("doc_type") != "fin_report":
            continue
        text = block.get("text", "") or ""
        lower_text = text.lower()
        if "сервис" not in lower_text:
            continue

        # сумма идёт после слова "составила"
        match = re.search(
            r"составила\s+([\d\s\u00a0]+)(?:\s*\()",
            text,
            re.IGNORECASE
        )
        if match is None:
            continue

        amount = parse_number(match.group(1))
        if amount is not None:
            return amount, block

    return None, None


def find_vat_invoice_sum(entities):
    for document in entities.get("primary_docs", []):
        if document.get("type") == "vat_invoice" and document.get("sum") is not None:
            return document.get("sum"), document
    return None, None


def note_vs_invoice(entities, blocks):
    findings = []

    note_sum, note_block = find_explanatory_sum(blocks)
    if note_sum is None:
        logger.info("note_vs_invoice: сумма сервиса в записке не найдена")
        return findings

    invoice_sum, invoice_document = find_vat_invoice_sum(entities)
    if invoice_sum is None:
        logger.info("note_vs_invoice: сумма счёта-фактуры не найдена")
        return findings

    difference = abs(note_sum - invoice_sum)
    if difference <= ARITHMETIC_TOLERANCE:
        return findings

    invoice_block = find_block(blocks, invoice_document.get("src"))
    if invoice_block is None:
        logger.warning("note_vs_invoice: не найден источник счёта-фактуры")
        return findings

    finding = {
        "id": "note_vs_invoice-1",
        "check": "sum_cross_doc",
        "category": "Расчёты",
        "title": "Сумма в пояснительной записке не совпадает со счёт-фактурой",
        "explanation": (
            f"В пояснительной записке указана стоимость сервиса "
            f"{note_sum:.2f} руб., а счёт-фактура подтверждает "
            f"{invoice_sum:.2f} руб. Расхождение составляет {difference:.2f} руб."
        ),
        "severity": "high",
        "confidence": 0.9,
        "manual_review": False,
        "sources": [
            {
                "src": note_block.get("id"),
                "doc": note_block.get("doc"),
                "page": note_block.get("page"),
                "quote": str(note_sum)
            },
            {
                "src": invoice_block.get("id"),
                "doc": invoice_block.get("doc"),
                "page": invoice_block.get("page"),
                "quote": str(invoice_sum)
            }
        ]
    }

    findings.append(finding)
    return findings
