from pipeline.checks.arithmetic import arith_row

entities = {
    "calc_rows": [
        {
            "num": "1",
            "name": "Разработка писем",
            "qty": 12,
            "price": 2000,
            "sum": 24000,
            "src": "contract:30:t0"
        },
        {
            "num": "2",
            "name": "Анализ продуктов",
            "qty": 5,
            "price": 2000,
            "sum": 15000,
            "src": "contract:30:t0"
        }
    ]
}

blocks = [
    {
        "id": "contract:30:t0",
        "doc": "contract",
        "page": 30
    }
]


findings = arith_row(entities, blocks)

print(findings)

assert len(findings) == 1
assert findings[0]["check"] == "arith_row"

print("Тест пройден")

# Без количества невозможно проверить арифметику
entities["calc_rows"][1]["qty"] = None
assert len(arith_row(entities, blocks)) == 0

# Без цены невозможно проверить арифметику
entities["calc_rows"][1]["qty"] = 5
entities["calc_rows"][1]["price"] = None
assert len(arith_row(entities, blocks)) == 0

# Без суммы невозможно проверить арифметику
entities["calc_rows"][1]["price"] = 2000
entities["calc_rows"][1]["sum"] = None
assert len(arith_row(entities, blocks)) == 0

print("Проверки отсутствующих данных пройдены")

# Проверяем допустимую погрешность
entities["calc_rows"][1]["sum"] = 10001
assert len(arith_row(entities, blocks)) == 0

entities["calc_rows"][1]["sum"] = 10002
assert len(arith_row(entities, blocks)) == 1

print("Проверки погрешности пройдены")

# Без источника замечание не создаём
assert len(arith_row(entities, [])) == 0

print("Проверка источника пройдена")