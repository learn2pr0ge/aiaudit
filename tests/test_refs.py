import logging

from pipeline.checks.refs import (
    ref_page,
    ref_requisites,
    parse_reference,
    parse_reference_date,
    normalize_number
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s | %(name)s | %(message)s"
)


entities = {
    "fin_rows": [
        {
            "num": "1",
            "name": "Ежемесячная оплата сервиса рассылок",
            "calc_sum": 250000.0,
            "fact_sum": 175000.0,
            "docs": [
                "Счет-оферта № БПСС-004377 от 03.07.25"
            ],
            "pages": [5],
            "src": "fin_report:2:t0"
        }
    ],
    "primary_docs": [
        {
            "type": "invoice",
            "number": "БПСС-004377",
            "date": "2025-07-03",
            "period": None,
            "page": 5,
            "src": "fin_report:5:b1"
        }
    ]
}


blocks = [
    {
        "id": "fin_report:2:t0",
        "doc": "fin_report.pdf",
        "doc_type": "fin_report",
        "kind": "table",
        "page": 2
    },
    {
        "id": "fin_report:5:b1",
        "doc": "fin_report.pdf",
        "doc_type": "fin_report",
        "kind": "text",
        "page": 5
    },
    {
        "id": "fin_report:7:b1",
        "doc": "fin_report.pdf",
        "doc_type": "fin_report",
        "kind": "text",
        "page": 7
    }
]


row = entities["fin_rows"][0]
primary_document = entities["primary_docs"][0]

original_reference = (
    "Счет-оферта № БПСС-004377 от 03.07.25"
)


# Проверяем разбор реквизитов

print("\nПроверка вспомогательных функций")


reference = parse_reference(original_reference)

assert reference["number"] == "БПСС-004377"
assert reference["date"] == "2025-07-03"
assert reference["raw"] == original_reference

print("Извлечение номера и даты — тест пройден")


reference = parse_reference(
    "Счет-фактура № 10983 от 30.11.2025"
)

assert reference["number"] == "10983"
assert reference["date"] == "2025-11-30"

print("Дата с четырёхзначным годом — тест пройден")


reference = parse_reference("Счет № УТ-4620")

assert reference["number"] == "УТ-4620"
assert reference["date"] is None

print("Ссылка без даты — тест пройден")


reference = parse_reference(
    "Бухгалтерская справка от 30.11.2025"
)

assert reference["number"] is None
assert reference["date"] == "2025-11-30"

print("Ссылка без номера — тест пройден")


reference = parse_reference("Первичный документ")

assert reference["number"] is None
assert reference["date"] is None

print("Ссылка без реквизитов — тест пройден")


assert parse_reference(None) == {}

print("Отсутствующая ссылка — тест пройден")


assert normalize_number(" № бпсс-004377 ") == (
    "БПСС-004377"
)

assert normalize_number(10983) == "10983"
assert normalize_number(None) is None

print("Нормализация номера — тест пройден")


assert parse_reference_date("03.07.25") == "2025-07-03"
assert parse_reference_date("03.07.2025") == "2025-07-03"
assert parse_reference_date("2025-07-03") == "2025-07-03"

print("Нормализация даты — тест пройден")


assert parse_reference_date("30.02.2025") is None
assert parse_reference_date("31.11.2025") is None
assert parse_reference_date(None) is None

print("Некорректные даты — тест пройден")


# Проверяем ссылки на страницы

print("\nПроверка ref_page")


assert len(ref_page(entities, blocks)) == 0

print("Корректная ссылка на страницу — тест пройден")


row["pages"] = [7]

findings = ref_page(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "ref_page"
assert findings[0]["severity"] == "medium"
assert len(findings[0]["sources"]) == 2
assert findings[0]["sources"][0]["page"] == 2
assert findings[0]["sources"][1]["page"] == 5

print("Неверная страница документа — тест пройден")


row["pages"] = [4, 5, 6]

assert len(ref_page(entities, blocks)) == 0

print("Документ среди нескольких страниц — тест пройден")


row["pages"] = [7, 8]

assert len(ref_page(entities, blocks)) == 1

print("Документ отсутствует на указанных страницах — тест пройден")


row["pages"] = None

assert len(ref_page(entities, blocks)) == 0

print("Отсутствующие страницы — тест пройден")


row["pages"] = [7]
row["docs"] = None

assert len(ref_page(entities, blocks)) == 0

print("Отсутствующие ссылки — тест пройден")


row["docs"] = [
    original_reference,
    "Счет № 123 от 01.11.2025"
]

findings = ref_page(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "ref_page"
assert findings[0]["sources"][1]["page"] == 5

print("Несколько ссылок — тест пройден")


row["docs"] = [original_reference]
primary_document["number"] = "99999"

assert len(ref_page(entities, blocks)) == 0

print("Документ с другим номером — тест пройден")


primary_document["number"] = "БПСС-004377"
primary_document["date"] = "2025-07-04"

assert len(ref_page(entities, blocks)) == 0

print("Документ с другой датой — тест пройден")


primary_document["date"] = "2025-07-03"
primary_document["page"] = None

assert len(ref_page(entities, blocks)) == 0

print("Неизвестная фактическая страница — тест пройден")


primary_document["page"] = 5
primary_document["number"] = None

assert len(ref_page(entities, blocks)) == 0

print("Отсутствующий номер первички — тест пройден")


primary_document["number"] = "БПСС-004377"

row["docs"] = [
    "Счет-оферта № БПСС-004377"
]

assert len(ref_page(entities, blocks)) == 1

print("Поиск по номеру без даты — тест пройден")


row["docs"] = [
    "Счет-оферта от 03.07.2025"
]

assert len(ref_page(entities, blocks)) == 0

print("Недостаточно реквизитов для поиска страницы — тест пройден")


row["docs"] = [original_reference]


# Неоднозначные совпадения не должны создавать ошибки

duplicate_document = {
    "type": "invoice",
    "number": "БПСС-004377",
    "date": "2025-07-03",
    "page": 7,
    "src": "fin_report:7:b1"
}

entities["primary_docs"].append(duplicate_document)

row["pages"] = [8]

assert len(ref_page(entities, blocks)) == 0

print("Несколько совпадающих документов — тест пройден")


row["pages"] = [7]

assert len(ref_page(entities, blocks)) == 0

print("Один из совпадающих документов на нужной странице — тест пройден")


entities["primary_docs"].pop()


row["pages"] = [7]

assert len(ref_page(entities, [])) == 0

print("Отсутствующие источники — тест пройден")


assert len(ref_page(entities, blocks[1:])) == 0

print("Отсутствующий источник финтаблицы — тест пройден")


assert len(ref_page(entities, [blocks[0]])) == 0

print("Отсутствующий источник первички — тест пройден")


row["pages"] = [5]


# Проверяем совпадение реквизитов

print("\nПроверка ref_requisites")


assert len(ref_requisites(entities, blocks)) == 0

print("Корректные реквизиты — тест пройден")


row["docs"] = [
    "Счет-оферта № БПСС-004378 от 03.07.25"
]

findings = ref_requisites(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "ref_requisites"
assert findings[0]["title"] == (
    "Номер первичного документа не совпадает"
)
assert findings[0]["severity"] == "medium"
assert len(findings[0]["sources"]) == 2

print("Неверный номер документа — тест пройден")


row["docs"] = [
    "Счет-оферта № БПСС-004377 от 04.07.25"
]

findings = ref_requisites(entities, blocks)

assert len(findings) == 1
assert findings[0]["title"] == (
    "Дата первичного документа не совпадает"
)

print("Неверная дата документа — тест пройден")


row["docs"] = [
    "Счет-оферта № БПСС-004378 от 04.07.25"
]

assert len(ref_requisites(entities, blocks)) == 0

print("Оба реквизита различаются, связь неоднозначна — тест пройден")


row["docs"] = [
    "Счет-оферта № бпсс-004377 от 03.07.2025"
]

assert len(ref_requisites(entities, blocks)) == 0

print("Различия регистра и формата даты — тест пройден")


row["docs"] = [
    "Счет-оферта № БПСС-004377"
]

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующая дата в ссылке — тест пройден")


row["docs"] = [
    "Счет-оферта от 03.07.2025"
]

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующий номер в ссылке — тест пройден")


row["docs"] = [original_reference]
primary_document["number"] = None

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующий номер первички — тест пройден")


primary_document["number"] = "БПСС-004377"
primary_document["date"] = None

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующая дата первички — тест пройден")


primary_document["date"] = "2025-07-03"
row["pages"] = [7]

assert len(ref_requisites(entities, blocks)) == 0

print("Документ на другой странице — тест пройден")


row["pages"] = None

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующие страницы — тест пройден")


row["pages"] = [5]
row["docs"] = None

assert len(ref_requisites(entities, blocks)) == 0

print("Отсутствующие ссылки — тест пройден")


row["docs"] = [
    original_reference,
    "Счет № 123 от 01.11.2025"
]

assert len(ref_requisites(entities, blocks)) == 0

print("Несколько ссылок на документы — тест пройден")

# Проверяем ошибку в реквизитах среди нескольких ссылок
row["docs"] = [
    "Счет-оферта № БПСС-004377 от 04.07.25",
    "Счет № 123 от 01.11.2025"
]

findings = ref_requisites(entities, blocks)

assert len(findings) == 1
assert findings[0]["title"] == (
    "Дата первичного документа не совпадает"
)

print("Ошибка реквизитов среди нескольких ссылок — тест пройден")

row["docs"] = [
    "Счет-оферта № БПСС-004377 от 04.07.25"
]

duplicate_document["page"] = 5

entities["primary_docs"].append(duplicate_document)

assert len(ref_requisites(entities, blocks)) == 0

print("Несколько подходящих документов — тест пройден")


entities["primary_docs"].pop()


assert len(ref_requisites(entities, [])) == 0

print("Отсутствующие источники реквизитов — тест пройден")


assert len(ref_requisites(entities, blocks[1:])) == 0

print("Отсутствующий источник таблицы — тест пройден")


assert len(ref_requisites(entities, [blocks[0]])) == 0

print("Отсутствующий источник документа — тест пройден")


row["docs"] = [original_reference]


# Проверяем отсутствие данных

print("\nОбщие проверки")


assert len(ref_page({}, blocks)) == 0
assert len(ref_requisites({}, blocks)) == 0

print("Пустой entities.json — тест пройден")


null_entities = {
    "fin_rows": None,
    "primary_docs": None
}

assert len(ref_page(null_entities, blocks)) == 0
assert len(ref_requisites(null_entities, blocks)) == 0

print("Обработка null — тест пройден")


empty_entities = {
    "fin_rows": [],
    "primary_docs": []
}

assert len(ref_page(empty_entities, blocks)) == 0
assert len(ref_requisites(empty_entities, blocks)) == 0

print("Пустые списки — тест пройден")


# Проверяем одновременную работу двух функций

second_row = {
    "num": "2",
    "name": "Оплата услуг",
    "docs": [
        "Счет-оферта № БПСС-004377 от 04.07.25"
    ],
    "pages": [5],
    "src": "fin_report:2:t0"
}

row["pages"] = [7]

entities["fin_rows"].append(second_row)

findings = []

findings.extend(ref_page(entities, blocks))
findings.extend(ref_requisites(entities, blocks))

assert len(findings) == 2

finding_ids = []
check_names = []

for finding in findings:
    assert finding["id"] not in finding_ids
    assert finding["severity"] == "medium"
    assert finding["category"] == "Реквизиты и ссылки"
    assert finding["confidence"] >= 0.9
    assert finding["manual_review"] is False
    assert len(finding["sources"]) == 2

    finding_ids.append(finding["id"])
    check_names.append(finding["check"])

assert "ref_page" in check_names
assert "ref_requisites" in check_names

print("Совместная работа двух проверок — тест пройден")


# Восстанавливаем корректные данные

entities["fin_rows"].pop()

row["pages"] = [5]
row["docs"] = [original_reference]

assert len(ref_page(entities, blocks)) == 0
assert len(ref_requisites(entities, blocks)) == 0

print("Повторная проверка корректных данных — тест пройден")

print("\nВсе тесты проверки реквизитов успешно пройдены")