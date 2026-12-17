import logging

from pipeline.checks.dates import (
    period_primary,
    period_invoice,
    period_screens
)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s | %(name)s | %(message)s"
)


entities = {
    "period": {
        "from": "2025-11-01",
        "to": "2025-11-30",
        "src": "act:1:b5"
    },
    "primary_docs": [
        {
            "type": "timesheet",
            "number": "123",
            "date": "2025-11-30",
            "period": ["2025-11-01", "2025-11-30"],
            "page": 3,
            "src": "fin_report:3:b1"
        }
    ],
    "invoice": {
        "number": "УТ-4620",
        "date": "2025-11-30",
        "period_text": "за ноябрь",
        "sum": 612816.94,
        "src": "invoice:1:b2"
    },
    "dates": [
        {
            "value": "2025-11",
            "raw": "ноябрь 2025",
            "page": 3,
            "src": "content_report:3:i1"
        }
    ]
}


blocks = [
    {
        "id": "act:1:b5",
        "doc": "act.pdf",
        "doc_type": "act",
        "kind": "text",
        "page": 1
    },
    {
        "id": "fin_report:3:b1",
        "doc": "fin_report.pdf",
        "doc_type": "fin_report",
        "kind": "text",
        "page": 3
    },
    {
        "id": "invoice:1:b2",
        "doc": "invoice.pdf",
        "doc_type": "invoice",
        "kind": "text",
        "page": 1
    },
    {
        "id": "content_report:3:i1",
        "doc": "content_report.pdf",
        "doc_type": "content_report",
        "kind": "image_ocr",
        "page": 3
    }
]


primary_document = entities["primary_docs"][0]
invoice = entities["invoice"]
screen_date = entities["dates"][0]
report_period = entities["period"]


# ==================================================
# PERIOD_PRIMARY
# ==================================================

print("\nПроверка period_primary")


assert len(period_primary(entities, blocks)) == 0
print("Корректный первичный документ — тест пройден")

primary_document["period"] = []

primary_document["date"] = "2025-10-31"

findings = period_primary(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "period_primary"
assert findings[0]["severity"] == "high"
assert len(findings[0]["sources"]) == 2

print("Дата первички до отчётного периода — тест пройден")


primary_document["date"] = "2025-12-01"

assert len(period_primary(entities, blocks)) == 1
print("Дата первички после отчётного периода — тест пройден")


primary_document["date"] = "2025-11-01"

assert len(period_primary(entities, blocks)) == 0
print("Дата на нижней границе периода — тест пройден")


primary_document["date"] = "2025-11-30"

assert len(period_primary(entities, blocks)) == 0
print("Дата на верхней границе периода — тест пройден")


primary_document["period"] = [
    "2025-10-01",
    "2025-10-31"
]

findings = period_primary(entities, blocks)

assert len(findings) == 1
assert findings[0]["title"] == (
    "Период первичного документа вне отчётного периода"
)

print("Некорректный период первички — тест пройден")


primary_document["period"] = [
    "2025-11-01",
    "2025-12-05"
]

assert len(period_primary(entities, blocks)) == 1
print("Частичный выход периода первички — тест пройден")


primary_document["period"] = [
    "2025-11-05",
    "2025-11-20"
]

assert len(period_primary(entities, blocks)) == 0
print("Период первички внутри отчётного — тест пройден")


primary_document["date"] = "2025-10-31"
primary_document["period"] = [
    "2025-10-01",
    "2025-10-31"
]

findings = period_primary(entities, blocks)

assert len(findings) == 1
assert findings[0]["title"] == (
    "Период первичного документа вне отчётного периода"
)

print("Приоритет периода над датой — тест пройден")


primary_document["date"] = None

assert len(period_primary(entities, blocks)) == 1
print("Отсутствующая дата не мешает проверке периода — тест пройден")


primary_document["period"] = None

assert len(period_primary(entities, blocks)) == 0
print("Отсутствующие дата и период — тест пройден")


primary_document["date"] = "2025-02-30"

assert len(period_primary(entities, blocks)) == 0
print("Невозможная дата первички — тест пройден")


primary_document["date"] = "2025-11-30"
primary_document["period"] = [
    "2025-11-30",
    "2025-11-01"
]

assert len(period_primary(entities, blocks)) == 0
print("Перепутанные границы периода — тест пройден")


primary_document["date"] = "2025-10-31"
primary_document["period"] = [
    "2025-11-01",
    "2025-11-30"
]

assert len(period_primary(entities, [])) == 0
print("Отсутствующие источники первички — тест пройден")


primary_document["date"] = "2025-11-30"

assert len(period_primary({}, blocks)) == 0
print("Пустые данные первички — тест пройден")

# Проверяем документы с несколькими текстовыми периодами
primary_document["type"] = "invoice"
primary_document["date"] = "2025-10-31"
primary_document["period"] = []
primary_document["text_periods"] = [
    ["2025-10-01", "2025-10-31"],
    ["2025-11-01", "2025-11-30"]
]

assert len(period_primary(entities, blocks)) == 0
print("Счёт включает отчётный месяц — тест пройден")


primary_document["text_periods"] = [
    ["2025-10-01", "2025-10-31"]
]

assert len(period_primary(entities, blocks)) == 1
print("Услуги вне отчётного периода — тест пройден")


primary_document["text_periods"] = []
primary_document["date"] = "2025-07-03"

assert len(period_primary(entities, blocks)) == 0
print("Счёт без достоверного периода — тест пройден")


primary_document["type"] = "payment_order"
primary_document["date"] = "2025-12-10"

assert len(period_primary(entities, blocks)) == 0
print("Оплата после отчётного периода — тест пройден")


primary_document["date"] = "2025-11-21"
primary_document["text_periods"] = [
    ["2025-10-01", "2025-10-31"]
]

assert len(period_primary(entities, blocks)) == 0
print("Оплата внутри отчётного периода — тест пройден")


primary_document["date"] = "2025-10-29"
primary_document["text_periods"] = [
    ["2025-09-01", "2025-10-31"]
]

assert len(period_primary(entities, blocks)) == 1
print("Дата и период оплаты вне отчётного — тест пройден")


# Восстанавливаем исходные данные
primary_document["type"] = "timesheet"
primary_document["date"] = "2025-11-30"
primary_document["period"] = [
    "2025-11-01",
    "2025-11-30"
]
primary_document["text_periods"] = []

# ==================================================
# PERIOD_INVOICE
# ==================================================

print("\nПроверка period_invoice")


assert len(period_invoice(entities, blocks)) == 0
print("Корректный счёт — тест пройден")


invoice["date"] = "2025-11-10"

findings = period_invoice(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "period_invoice"
assert findings[0]["title"] == (
    "Счёт выставлен до окончания отчётного периода"
)
assert len(findings[0]["sources"]) == 2

print("Счёт выставлен раньше окончания периода — тест пройден")


invoice["date"] = "2025-12-05"

assert len(period_invoice(entities, blocks)) == 0
print("Счёт выставлен после окончания периода — тест пройден")


invoice["date"] = "2025-11-30"
invoice["period_text"] = "за октябрь"

findings = period_invoice(entities, blocks)

assert len(findings) == 1
assert findings[0]["title"] == (
    "Период счёта не соответствует периоду акта"
)

print("Неверный месяц счёта — тест пройден")


invoice["period_text"] = "за ноябрь 2024"

assert len(period_invoice(entities, blocks)) == 1
print("Неверный год счёта — тест пройден")


invoice["period_text"] = "за ноябрь 2025"

assert len(period_invoice(entities, blocks)) == 0
print("Месяц и год счёта совпадают — тест пройден")


invoice["period_text"] = "за ноябрь 2025 г."

assert len(period_invoice(entities, blocks)) == 0
print("Период счёта с обозначением года — тест пройден")


invoice["period_text"] = "2025-11"

assert len(period_invoice(entities, blocks)) == 0
print("Период счёта в формате ISO — тест пройден")


invoice["date"] = "2025-11-10"
invoice["period_text"] = "за октябрь"

findings = period_invoice(entities, blocks)

assert len(findings) == 2
assert findings[0]["id"] != findings[1]["id"]

print("Две ошибки в счёте одновременно — тест пройден")


invoice["date"] = None

assert len(period_invoice(entities, blocks)) == 1
print("Отсутствующая дата счёта — тест пройден")


invoice["date"] = "2025-11-10"
invoice["period_text"] = None

assert len(period_invoice(entities, blocks)) == 1
print("Отсутствующий период счёта — тест пройден")


invoice["date"] = None

assert len(period_invoice(entities, blocks)) == 0
print("Отсутствующие дата и период счёта — тест пройден")


invoice["date"] = "2025-11-30"
invoice["period_text"] = "неизвестный период"

assert len(period_invoice(entities, blocks)) == 0
print("Неоднозначный период счёта — тест пройден")


invoice["date"] = "2025-11-31"
invoice["period_text"] = "за ноябрь"

assert len(period_invoice(entities, blocks)) == 0
print("Невозможная дата счёта — тест пройден")


invoice["date"] = "2025-11-10"

assert len(period_invoice(entities, [])) == 0
print("Отсутствующие источники счёта — тест пройден")


invoice["date"] = "2025-11-30"

assert len(period_invoice({}, blocks)) == 0
print("Пустые данные счёта — тест пройден")


# ==================================================
# PERIOD_SCREENS
# ==================================================

print("\nПроверка period_screens")


assert len(period_screens(entities, blocks)) == 0
print("Корректный месяц скриншота — тест пройден")


screen_date["value"] = "2025-10"
screen_date["raw"] = "октябрь 2025"

findings = period_screens(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "period_screens"
assert findings[0]["severity"] == "high"
assert len(findings[0]["sources"]) == 2
assert findings[0]["sources"][0]["quote"] == "октябрь 2025"

print("Предыдущий месяц на скриншоте — тест пройден")


screen_date["value"] = "2025-12"

assert len(period_screens(entities, blocks)) == 1
print("Следующий месяц на скриншоте — тест пройден")


screen_date["value"] = "2025-09"

assert len(period_screens(entities, blocks)) == 1
print("Сентябрь вместо ноября — тест пройден")


screen_date["value"] = "2024-11"

assert len(period_screens(entities, blocks)) == 1
print("Неверный год на скриншоте — тест пройден")


screen_date["value"] = "2025-11-15"

assert len(period_screens(entities, blocks)) == 0
print("Точная дата внутри периода — тест пройден")


screen_date["value"] = "2025-10-31"

assert len(period_screens(entities, blocks)) == 1
print("Точная дата до периода — тест пройден")


screen_date["value"] = "2025-12-01"

assert len(period_screens(entities, blocks)) == 1
print("Точная дата после периода — тест пройден")


screen_date["value"] = "2025-11-01"

assert len(period_screens(entities, blocks)) == 0
print("Нижняя граница даты скриншота — тест пройден")


screen_date["value"] = "2025-11-30"

assert len(period_screens(entities, blocks)) == 0
print("Верхняя граница даты скриншота — тест пройден")


screen_date["value"] = None

assert len(period_screens(entities, blocks)) == 0
print("Отсутствующая дата скриншота — тест пройден")


screen_date["value"] = "2025-13"

assert len(period_screens(entities, blocks)) == 0
print("Некорректный месяц скриншота — тест пройден")


screen_date["value"] = "2025-02-30"

assert len(period_screens(entities, blocks)) == 0
print("Невозможная дата скриншота — тест пройден")


screen_date["value"] = "2025-10"
screen_date["src"] = "fin_report:3:b1"

assert len(period_screens(entities, blocks)) == 0
print("Дата из другого документа — тест пройден")


screen_date["src"] = "content_report:3:i1"
blocks[3]["kind"] = "text"

assert len(period_screens(entities, blocks)) == 0
print("Дата из обычного текста отчёта — тест пройден")


blocks[3]["kind"] = "image_ocr"

assert len(period_screens(entities, [])) == 0
print("Отсутствующий источник скриншота — тест пройден")


screen_date["value"] = "2025-11"
report_period["from"] = "2025-11-10"

assert len(period_screens(entities, blocks)) == 0
print("Пересечение неполной даты с периодом — тест пройден")


report_period["from"] = "2025-11-01"

assert len(period_screens({}, blocks)) == 0
print("Пустые данные скриншотов — тест пройден")


# Проверяем даты на отсканированных страницах
blocks[3]["kind"] = "scan_ocr"

screen_date["value"] = "2025-11-15"
screen_date["raw"] = "15.11.2025"

assert len(period_screens(entities, blocks)) == 0
print("Корректная дата scan_ocr — тест пройден")


screen_date["value"] = "2025-10-31"
screen_date["raw"] = "31.10.2025"

findings = period_screens(entities, blocks)

assert len(findings) == 1
assert findings[0]["check"] == "period_screens"
assert len(findings[0]["sources"]) == 2
assert findings[0]["sources"][0]["quote"] == "31.10.2025"

print("Дата scan_ocr до периода — тест пройден")


screen_date["value"] = "2025-12-18"
screen_date["raw"] = "18.12.2025"

assert len(period_screens(entities, blocks)) == 1
print("Дата scan_ocr после периода — тест пройден")


screen_date["value"] = None
screen_date["raw"] = None

assert len(period_screens(entities, blocks)) == 0
print("Отсутствующая дата scan_ocr — тест пройден")


# Восстанавливаем данные для последующих тестов
blocks[3]["kind"] = "image_ocr"
screen_date["value"] = "2025-11"
screen_date["raw"] = "ноябрь 2025"

# ==================================================
# ОБЩИЕ ПРОВЕРКИ
# ==================================================

print("\nОбщие проверки")


report_period["from"] = None

assert len(period_primary(entities, blocks)) == 0
assert len(period_invoice(entities, blocks)) == 0
assert len(period_screens(entities, blocks)) == 0

print("Отсутствующий отчётный период — тест пройден")


report_period["from"] = "2025-12-01"

assert len(period_primary(entities, blocks)) == 0
assert len(period_invoice(entities, blocks)) == 0
assert len(period_screens(entities, blocks)) == 0

print("Некорректные границы отчётного периода — тест пройден")


report_period["from"] = "2025-11-01"


null_entities = {
    "period": None,
    "primary_docs": None,
    "invoice": None,
    "dates": None
}

assert len(period_primary(null_entities, blocks)) == 0
assert len(period_invoice(null_entities, blocks)) == 0
assert len(period_screens(null_entities, blocks)) == 0

print("Обработка null — тест пройден")


empty_entities = {
    "period": entities["period"],
    "primary_docs": [],
    "invoice": {},
    "dates": []
}

assert len(period_primary(empty_entities, blocks)) == 0
assert len(period_invoice(empty_entities, blocks)) == 0
assert len(period_screens(empty_entities, blocks)) == 0

print("Пустые документы при корректном периоде — тест пройден")


primary_document["date"] = "2025-10-31"
primary_document["period"] = [
    "2025-10-01",
    "2025-10-31"
]

invoice["date"] = "2025-11-10"
invoice["period_text"] = "за октябрь"

screen_date["value"] = "2025-10"
screen_date["raw"] = "октябрь 2025"


# Проверяем наличие источника отчётного периода
blocks_without_period = blocks[1:]

assert len(period_primary(entities, blocks_without_period)) == 0
assert len(period_invoice(entities, blocks_without_period)) == 0
assert len(period_screens(entities, blocks_without_period)) == 0

print("Отсутствующий источник периода акта — тест пройден")


# Проверяем все функции на одном наборе данных с ошибками
findings = []

findings.extend(period_primary(entities, blocks))
findings.extend(period_invoice(entities, blocks))
findings.extend(period_screens(entities, blocks))

assert len(findings) == 4

finding_ids = []

for finding in findings:
    assert finding["id"] not in finding_ids
    assert finding["category"] == "Даты и период"
    assert finding["severity"] == "high"
    assert finding["confidence"] >= 0.9
    assert finding["manual_review"] is False
    assert len(finding["sources"]) == 2

    finding_ids.append(finding["id"])

print("Совместная проверка трёх функций — тест пройден")


# Восстанавливаем корректные данные
primary_document["date"] = "2025-11-30"
primary_document["period"] = [
    "2025-11-01",
    "2025-11-30"
]

invoice["date"] = "2025-11-30"
invoice["period_text"] = "за ноябрь"

screen_date["value"] = "2025-11"
screen_date["raw"] = "ноябрь 2025"

assert len(period_primary(entities, blocks)) == 0
assert len(period_invoice(entities, blocks)) == 0
assert len(period_screens(entities, blocks)) == 0

print("Повторная проверка корректных документов — тест пройден")

print("\nВсе тесты проверки дат успешно пройдены")