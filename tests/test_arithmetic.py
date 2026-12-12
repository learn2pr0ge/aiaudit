from pipeline.checks.arithmetic import arith_row, arith_total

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

act_entities = {
    "act_rows": [
        {
            "num": "7.1.3",
            "name": "Разработка писем",
            "plan": {
                "qty": 70,
                "price": 27500.0,
                "sum": 1925000.0
            },
            "fact": {
                "qty": 11,
                "price": 27500.0,
                "sum": 302500.0
            },
            "src": "act:2:t0"
        }
    ]
}

act_blocks = [
    {
        "id": "act:2:t0",
        "doc": "act",
        "page": 2
    }
]


# Корректные расчёты не должны создавать замечания
findings = arith_row(act_entities, act_blocks)
assert len(findings) == 0

print("Проверка корректного акта пройдена")

# Проверяем ошибку в плановой стоимости
act_entities["act_rows"][0]["plan"]["sum"] = 2000000.0

findings = arith_row(act_entities, act_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка расчёта плановой стоимости в акте"

print("Проверка ошибки плана пройдена")

# Проверяем ошибку в фактической стоимости
act_entities["act_rows"][0]["plan"]["sum"] = 1925000.0
act_entities["act_rows"][0]["fact"]["sum"] = 350000.0

findings = arith_row(act_entities, act_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка расчёта фактической стоимости в акте"

print("Проверка ошибки факта пройдена")

# Проверяем одновременное наличие двух ошибок
act_entities["act_rows"][0]["plan"]["sum"] = 2000000.0

findings = arith_row(act_entities, act_blocks)
assert len(findings) == 2

print("Проверка двух ошибок акта пройдена")

# Отсутствие плановой суммы не мешает проверять факт
del act_entities["act_rows"][0]["plan"]["sum"]

findings = arith_row(act_entities, act_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка расчёта фактической стоимости в акте"

print("Проверка отсутствующей плановой суммы пройдена")

total_entities = {
    "calc_rows": [
        {
            "sum": 24000.0,
            "src": "contract:30:t0"
        },
        {
            "sum": 10000.0,
            "src": "contract:30:t0"
        }
    ],
    "calc_total": {
        "sum": 34000.0,
        "src": "contract:30:t0"
    },
    "act_rows": [
        {
            "plan": {"sum": 100000.0},
            "fact": {"sum": 50000.0},
            "src": "act:2:t0"
        },
        {
            "plan": {"sum": 200000.0},
            "fact": {"sum": 150000.0},
            "src": "act:2:t0"
        }
    ],
    "act_totals": {
        "plan": 300000.0,
        "fact": 200000.0,
        "src": "act:2:t0"
    },
    "fin_rows": [
        {
            "calc_sum": 250000.0,
            "fact_sum": 175000.0,
            "src": "fin_report:2:t0"
        },
        {
            "calc_sum": 597000.0,
            "fact_sum": 597000.0,
            "src": "fin_report:2:t0"
        }
    ],
    "fin_totals": {
        "calc_sum": 847000.0,
        "fact_sum": 772000.0,
        "src": "fin_report:2:t0"
    }
}

total_blocks = [
    {
        "id": "contract:30:t0",
        "doc": "contract",
        "page": 30
    },
    {
        "id": "act:2:t0",
        "doc": "act",
        "page": 2
    },
    {
        "id": "fin_report:2:t0",
        "doc": "fin_report",
        "page": 2
    }
]

# Правильные итоги не должны создавать замечания
findings = arith_total(total_entities, total_blocks)
assert len(findings) == 0

print("Проверка корректных итогов пройдена")


# Ошибка итога калькуляции
total_entities["calc_total"]["sum"] = 35000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["check"] == "arith_total"
assert findings[0]["title"] == "Ошибка итоговой суммы калькуляции"

print("Проверка итога калькуляции пройдена")


# Ошибка планового итога акта
total_entities["calc_total"]["sum"] = 34000.0
total_entities["act_totals"]["plan"] = 310000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка плановой итоговой суммы акта"

print("Проверка планового итога акта пройдена")


# Ошибка фактического итога акта
total_entities["act_totals"]["plan"] = 300000.0
total_entities["act_totals"]["fact"] = 210000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка фактической итоговой суммы акта"

print("Проверка фактического итога акта пройдена")


# Ошибка планового итога финансового отчёта
total_entities["act_totals"]["fact"] = 200000.0
total_entities["fin_totals"]["calc_sum"] = 850000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка планового итога финансового отчёта"

print("Проверка планового итога финотчёта пройдена")


# Ошибка фактического итога финансового отчёта
total_entities["fin_totals"]["calc_sum"] = 847000.0
total_entities["fin_totals"]["fact_sum"] = 780000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка фактического итога финансового отчёта"

print("Проверка фактического итога финотчёта пройдена")

# Отсутствие суммы строки не должно создавать ложную ошибку
total_entities["fin_rows"][0]["fact_sum"] = None

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 0

print("Проверка неполных данных пройдена")


# Без указанного итога сравнение невозможно
total_entities["fin_rows"][0]["fact_sum"] = 175000.0
total_entities["fin_totals"]["fact_sum"] = None

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 0

print("Проверка отсутствующего итога пройдена")


# Проверяем допустимую погрешность
total_entities["fin_totals"]["fact_sum"] = 772001.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 0

total_entities["fin_totals"]["fact_sum"] = 772002.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1

print("Проверка погрешности итогов пройдена")


# Без источников замечания не создаются
findings = arith_total(total_entities, [])
assert len(findings) == 0

print("Проверка источников итогов пройдена")


# Пустые документы не должны создавать замечания
findings = arith_total({}, total_blocks)
assert len(findings) == 0

print("Проверка пустых документов пройдена")


# Проверяем одновременное наличие нескольких ошибок
total_entities["calc_total"]["sum"] = 35000.0

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 2
assert findings[0]["id"] == "arith_total-1"
assert findings[1]["id"] == "arith_total-2"

print("Проверка нескольких ошибок итогов пройдена")


# Без источника отдельной строки итог не проверяем
total_entities["calc_rows"][0]["src"] = None

findings = arith_total(total_entities, total_blocks)
assert len(findings) == 1
assert findings[0]["title"] == "Ошибка фактического итога финансового отчёта"

print("Проверка отсутствующего источника строки пройдена")