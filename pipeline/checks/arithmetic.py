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
        return None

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
        "sources": [
            {
                "src": source_id,
                "doc": source_block.get("doc"),
                "page": source_block.get("page"),
                "quote": str(actual_sum)
            }
        ]
    }

    return finding



def arith_row(entities, blocks):
    findings = []

    for row in entities.get("calc_rows") or []:
        finding = check_row(
            row,
            row,
            blocks,
            "Ошибка расчёта стоимости в калькуляции",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)
            

    for row in entities.get("act_rows") or []:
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
    # Пустая таблица не позволяет проверить итог
    if not rows:
        return None

    calculated_total = 0.0

    for row in rows:
        values = row

        if section is not None:
            values = row.get(section) or {}

        amount = values.get(field_name)

        # Неполные данные могут привести к ложному замечанию
        if amount is None:
            return None

        calculated_total += amount

    return calculated_total


def check_total(rows, field_name, totals, total_field,
                blocks, title, finding_number, section=None):

    calculated_total = calculate_total(
        rows, field_name, section
    )

    actual_total = totals.get(total_field)

    # Без полной суммы строк и указанного итога сравнение невозможно
    if calculated_total is None or actual_total is None:
        return None

    difference = abs(calculated_total - actual_total)

    # Незначительные расхождения могут возникать при округлении
    if difference <= ARITHMETIC_TOLERANCE:
        return None

    source_id = totals.get("src")
    source_block = find_block(blocks, source_id)

    # Без подтверждающего источника замечание не создаём
    if source_block is None:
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

    # Проверяем плановый итог финансового отчёта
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

    # Проверяем фактический итог финансового отчёта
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

    return findings

def find_primary_document(row, primary_docs):
    document_refs = row.get("docs") or []
    pages = row.get("pages") or []

    # Без реквизитов и страниц нельзя надёжно связать документы
    if not document_refs or not pages:
        return None

    # Несколько документов могут подтверждать разные части суммы
    if len(document_refs) != 1:
        return None

    # Подготавливаем реквизиты один раз перед поиском
    reference = document_refs[0]
    reference = reference.replace("№", " ")
    reference = reference.replace(",", " ")
    reference = reference.replace(";", " ")

    reference_parts = reference.split()

    matching_documents = []

    for document in primary_docs:
        number = document.get("number")
        page = document.get("page")

        if not number or page not in pages:
            continue

        # Сравниваем номер целиком, чтобы не спутать 123 и 1234
        if str(number) in reference_parts:
            matching_documents.append(document)

    # Неоднозначное соответствие может привести к ложной ошибке
    if len(matching_documents) != 1:
        return None

    return matching_documents[0]

def sum_vs_primary(entities, blocks):
    findings = []

    fin_rows = entities.get("fin_rows") or []
    primary_docs = entities.get("primary_docs") or []

    for row in fin_rows:
        fact_sum = row.get("fact_sum")

        if fact_sum is None:
            continue

        primary_document = find_primary_document(
            row, primary_docs
        )

        if primary_document is None:
            continue

        primary_sum = primary_document.get("sum")

        if primary_sum is None:
            continue

        # Детализация может содержать расходы за разные периоды
        if primary_document.get("items"):
            continue

        difference = abs(fact_sum - primary_sum)

        if difference <= ARITHMETIC_TOLERANCE:
            continue

        row_source_id = row.get("src")
        primary_source_id = primary_document.get("src")

        row_block = find_block(blocks, row_source_id)
        primary_block = find_block(blocks, primary_source_id)

        # Замечание должно подтверждаться обоими документами
        if row_block is None or primary_block is None:
            continue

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
                {
                    "src": row_source_id,
                    "doc": row_block.get("doc"),
                    "page": row_block.get("page"),
                    "quote": str(fact_sum)
                },
                {
                    "src": primary_source_id,
                    "doc": primary_block.get("doc"),
                    "page": primary_block.get("page"),
                    "quote": str(primary_sum)
                }
            ]
        }

        findings.append(finding)

    return findings

