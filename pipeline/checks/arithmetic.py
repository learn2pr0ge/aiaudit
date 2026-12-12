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
    if difference <= 1:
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

    for row in entities.get("calc_rows", []):
        finding = check_row(
            row,
            row,
            blocks,
            "Ошибка расчёта стоимости в калькуляции",
            len(findings) + 1
        )

        if finding is not None:
            findings.append(finding)
            

    for row in entities.get("act_rows", []):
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

