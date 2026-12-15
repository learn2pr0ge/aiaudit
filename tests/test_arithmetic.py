import logging

from pipeline.checks.arithmetic import (
    arith_row,
    arith_total,
    sum_vs_primary
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s | %(name)s | %(message)s"
)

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

# Проверяем фактический итог акта с пустыми строками
fact_entities = {
    "act_rows": [
        {
            "fact": {
                "qty": 2,
                "price": 50000.0,
                "sum": 100000.0
            },
            "src": "act:2:t0"
        },
        {
            "fact": {
                "qty": None,
                "price": None,
                "sum": None
            },
            "src": "act:2:t0"
        }
    ],
    "act_totals": {
        "fact": 100000.0,
        "unconfirmed": 0.0,
        "src": "act:2:t0"
    }
}

fact_row = fact_entities["act_rows"][1]
fact_totals = fact_entities["act_totals"]


# Пустая строка не мешает проверять итог
assert len(arith_total(fact_entities, act_blocks)) == 0

fact_totals["fact"] = 110000.0

findings = arith_total(fact_entities, act_blocks)

assert len(findings) == 1
assert findings[0]["title"] == "Ошибка фактической итоговой суммы акта"

print("Проверка полностью пустой строки пройдена")


# При частично заполненной строке итог не проверяем
fact_row["fact"]["qty"] = 1

assert len(arith_total(fact_entities, act_blocks)) == 0

fact_row["fact"]["qty"] = None

print("Проверка частично заполненной строки пройдена")


# Учитываем неподтверждённые расходы
fact_totals["unconfirmed"] = 20000.0
fact_totals["fact"] = 80000.0

assert len(arith_total(fact_entities, act_blocks)) == 0

print("Проверка корректного итога с неподтверждёнными расходами пройдена")


# Проверяем ошибку после вычитания расходов
fact_totals["fact"] = 90000.0

findings = arith_total(fact_entities, act_blocks)

assert len(findings) == 1
assert findings[0]["check"] == "arith_total"
assert "10000.00" in findings[0]["explanation"]

print("Проверка неверного итога с неподтверждёнными расходами пройдена")


# При нулевых расходах проверяем обычный итог
fact_totals["unconfirmed"] = 0.0
fact_totals["fact"] = 100000.0

assert len(arith_total(fact_entities, act_blocks)) == 0

fact_totals["fact"] = 110000.0

assert len(arith_total(fact_entities, act_blocks)) == 1

print("Проверка нулевых неподтверждённых расходов пройдена")


# Проверяем отсутствующее значение расходов
fact_totals["unconfirmed"] = None
fact_totals["fact"] = 100000.0

assert len(arith_total(fact_entities, act_blocks)) == 0

fact_totals["fact"] = 110000.0

assert len(arith_total(fact_entities, act_blocks)) == 1

print("Проверка отсутствующих неподтверждённых расходов пройдена")


# Без заполненных фактических строк итог не проверяем
fact_entities["act_rows"][0]["fact"] = {
    "qty": None,
    "price": None,
    "sum": None
}

assert len(arith_total(fact_entities, act_blocks)) == 0

print("Проверка полностью пустого факта пройдена")

primary_entities = {
    "fin_rows": [
        {
            "num": "1",
            "name": "Ежемесячная оплата сервиса рассылок",
            "fact_sum": 175000.0,
            "docs": ["Счёт-фактура № 10983"],
            "pages": [12],
            "src": "fin_report:2:t0"
        }
    ],
    "primary_docs": [
        {
            "type": "invoice",
            "number": "10983",
            "sum": 180000.0,
            "page": 12,
            "src": "fin_report:12:b4"
        }
    ]
}

primary_blocks = [
    {
        "id": "fin_report:2:t0",
        "doc": "fin_report",
        "page": 2
    },
    {
        "id": "fin_report:12:b4",
        "doc": "fin_report",
        "page": 12
    }
]

# Проверяем обнаружение расхождения
findings = sum_vs_primary(primary_entities, primary_blocks)

assert len(findings) == 1
assert findings[0]["check"] == "sum_vs_primary"
assert len(findings[0]["sources"]) == 2

print("Проверка расхождения с первичкой пройдена")


# Одинаковые суммы не должны создавать замечание
primary_entities["fin_rows"][0]["fact_sum"] = 180000.0

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка совпадающих сумм пройдена")


# Проверяем допустимую погрешность
primary_entities["fin_rows"][0]["fact_sum"] = 179999.0

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

primary_entities["fin_rows"][0]["fact_sum"] = 179998.0

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 1

print("Проверка погрешности первички пройдена")


# Без суммы финансового отчёта проверку пропускаем
primary_entities["fin_rows"][0]["fact_sum"] = None

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующей фактической суммы пройдена")


# Без суммы первичного документа проверку пропускаем
primary_entities["fin_rows"][0]["fact_sum"] = 175000.0
primary_entities["primary_docs"][0]["sum"] = None

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующей суммы первички пройдена")

# Документ с другим номером не должен использоваться
primary_entities["primary_docs"][0]["sum"] = 180000.0
primary_entities["primary_docs"][0]["number"] = "10984"

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка несовпадающего номера пройдена")


# Частичное совпадение номера недостаточно
primary_entities["primary_docs"][0]["number"] = "1098"

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка частичного совпадения номера пройдена")


# Ошибочная ссылка на страницу не мешает поиску по номеру
primary_entities["primary_docs"][0]["number"] = "10983"
primary_entities["primary_docs"][0]["page"] = 15
primary_blocks[1]["page"] = 15

findings = sum_vs_primary(primary_entities, primary_blocks)

assert len(findings) == 1
assert findings[0]["sources"][1]["page"] == 15

# Восстанавливаем страницу для следующих тестов
primary_entities["primary_docs"][0]["page"] = 12
primary_blocks[1]["page"] = 12

print("Проверка поиска документа на другой странице пройдена")


# Без ссылки на документ проверку пропускаем
primary_entities["primary_docs"][0]["page"] = 12
primary_entities["fin_rows"][0]["docs"] = []

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующих реквизитов пройдена")


# Без указания страницы проверку пропускаем
primary_entities["fin_rows"][0]["docs"] = [
    "Счёт-фактура № 10983"
]
primary_entities["fin_rows"][0]["pages"] = []

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующей страницы пройдена")

# Несколько ссылок могут относиться к разным частям суммы
primary_entities["fin_rows"][0]["pages"] = [12]
primary_entities["fin_rows"][0]["docs"] = [
    "Счёт-фактура № 10983",
    "Счёт-фактура № 10984"
]

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка нескольких ссылок пройдена")


# Неоднозначное соответствие первичных документов
primary_entities["fin_rows"][0]["docs"] = [
    "Счёт-фактура № 10983"
]

primary_entities["primary_docs"].append({
    "type": "invoice",
    "number": "10983",
    "sum": 190000.0,
    "page": 12,
    "src": "fin_report:12:b4"
})

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка неоднозначного соответствия пройдена")


# Документы с детализацией пока не сравниваем целиком
primary_entities["primary_docs"].pop()

primary_entities["primary_docs"][0]["items"] = [
    {"sum": 100000.0},
    {"sum": 80000.0}
]

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка документа с детализацией пройдена")


# Без подтверждающих источников замечание не создаём
primary_entities["primary_docs"][0]["items"] = []

assert len(sum_vs_primary(primary_entities, [])) == 0

print("Проверка отсутствующих источников пройдена")


# Проверяем отсутствие одного из двух источников
assert len(sum_vs_primary(primary_entities, primary_blocks[:1])) == 0

print("Проверка отсутствующего источника первички пройдена")


# Пустые данные не должны создавать замечания
assert len(sum_vs_primary({}, primary_blocks)) == 0

print("Проверка пустых данных первички пройдена")


# После восстановления данных ошибка снова обнаруживается
assert len(sum_vs_primary(primary_entities, primary_blocks)) == 1

print("Повторная проверка расхождения пройдена")

# Проверяем выбор счёта-фактуры среди нескольких документов
primary_row = primary_entities["fin_rows"][0]
primary_document = primary_entities["primary_docs"][0]

primary_row["docs"] = [
    "Счет-оферта № БПСС-004377 от 03.07.25",
    "с\\ф № 10983 от 30.11.25",
    "Акт № 10937 от 30.11.25",
    "счет №11095 от 30.11.25"
]

primary_row["pages"] = [5]
primary_row["fact_sum"] = 175000.0

primary_document["type"] = "vat_invoice"
primary_document["sum"] = 180000.0
primary_document["date"] = "2025-11-30"

findings = sum_vs_primary(primary_entities, primary_blocks)

assert len(findings) == 1
assert findings[0]["check"] == "sum_vs_primary"
assert "5000.00" in findings[0]["explanation"]
assert len(findings[0]["sources"]) == 2

print("Проверка выбора счёта-фактуры пройдена")


# При совпадающих суммах замечание не создаём
primary_row["fact_sum"] = 180000.0

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка совпадения сумм нескольких документов пройдена")


# Без суммы счёта-фактуры сравнение невозможно
primary_row["fact_sum"] = 175000.0
primary_document["sum"] = None

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующей суммы счёта-фактуры пройдена")


# Документ другого типа не используем вместо счёта-фактуры
primary_document["sum"] = 180000.0
primary_document["type"] = "payment_order"

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка несовпадающего типа документа пройдена")


# Несколько счетов-фактур не позволяют однозначно выбрать сумму
primary_document["type"] = "vat_invoice"

primary_row["docs"].append(
    "Счёт-фактура № 10984 от 30.11.25"
)

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка нескольких счетов-фактур пройдена")

# Восстанавливаем единственную ссылку на счёт-фактуру
primary_row["docs"].pop()

# Несовпадающая дата исключает сопоставление
primary_document["date"] = "2025-10-30"

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка несовпадающей даты пройдена")


# Без даты нельзя подтвердить соответствие документов
primary_document["date"] = None

assert len(sum_vs_primary(primary_entities, primary_blocks)) == 0

print("Проверка отсутствующей даты пройдена")


# При совпадении реквизитов проверяем сумму
primary_document["date"] = "2025-11-30"

findings = sum_vs_primary(primary_entities, primary_blocks)

assert len(findings) == 1
assert "5000.00" in findings[0]["explanation"]

print("Проверка совпадающей даты пройдена")

null_entities = {
    "calc_rows": None,
    "calc_total": None,
    "act_rows": None,
    "act_totals": None,
    "fin_rows": None,
    "fin_totals": None,
    "primary_docs": None
}

# Отсутствующие строки не должны приводить к ошибке
assert arith_row(null_entities, []) == []

print("Проверка null в arith_row пройдена")


# Без строк и итогов невозможно проверить сумму
assert arith_total(null_entities, []) == []

print("Проверка null в arith_total пройдена")


# Без финансовых и первичных документов сравнение невозможно
assert sum_vs_primary(null_entities, []) == []

print("Проверка null в sum_vs_primary пройдена")