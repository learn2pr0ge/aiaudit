def find_block(blocks, source_id):
    for block in blocks:
        if block.get("id") == source_id:
            return block

    return None


def arith_row(entities, blocks):
    findings = []

    for row in entities.get("calc_rows", []):
        quantity = row.get("qty")
        price = row.get("price")
        actual_sum = row.get("sum")

        # Без всех трёх значений проверить расчёт невозможно
        if quantity is None or price is None or actual_sum is None:
            continue

        expected_sum = quantity * price
        difference = abs(expected_sum - actual_sum)

        # Допустимая погрешность составляет 1 рубль
        if difference <= 1:
            continue

        source_id = row.get("src")
        source_block = find_block(blocks, source_id)

        # Без подтверждающего источника замечание не создаём
        if source_block is None:
            continue

        finding = {
            "id": f"arith_row-{len(findings) + 1}",
            "check": "arith_row",
            "category": "Расчёты",
            "title": "Ошибка расчёта стоимости в калькуляции",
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

        findings.append(finding)

    return findings