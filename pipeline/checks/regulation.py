"""
Проверки оформления по регламенту: шапка акта, прибыль в расчёте,
курс валют, порядок строк финтаблицы. Работают по правилам, без LLM.
"""

import logging
import re

logger = logging.getLogger(__name__)


def find_block(blocks, source_id):
    if not source_id:
        return None
    for block in blocks:
        if block.get("id") == source_id:
            return block
    return None


def make_source(block, quote):
    return {
        "src": block.get("id"),
        "doc": block.get("doc"),
        "page": block.get("page"),
        "quote": quote
    }


# В акте не должно оставаться пометки шаблона "Приложение № 4 к Договору":
# это уже сам акт, а не форма из приложения к договору
def act_header(entities, blocks):
    findings = []

    for block in blocks:
        if block.get("doc_type") != "act":
            continue
        if block.get("page") != 1:
            continue

        block_text = block.get("text", "") or ""

        # пометка приложения к договору; "к Договору" может быть
        # в соседней строке, поэтому не требуем его в том же блоке
        match = re.search(
            r"Приложение\s*№?\s*4\b(?:\s+к\s+Договору)?",
            block_text,
            re.IGNORECASE
        )
        if match is None:
            continue

        finding = {
            "id": f"act_header-{len(findings) + 1}",
            "check": "act_header",
            "category": "Регламент",
            "title": "В акте осталась пометка шаблона",
            "explanation": (
                f"В шапке акта указано «{match.group(0)}». "
                f"Это пометка формы из приложения к договору, "
                f"в подписываемом акте её быть не должно."
            ),
            "severity": "low",
            "confidence": 0.9,
            "manual_review": False,
            "sources": [make_source(block, match.group(0))]
        }

        findings.append(finding)

    return findings


# собираем весь текст таблицы в одну строку, чтобы искать ключевые слова
def table_flat_text(block):
    parts = []
    for row in block.get("rows", []):
        for cell in row:
            if cell:
                parts.append(cell)
    return " ".join(parts)


# В цену договора не входит прибыль исполнителя. Если в расчёте стоимости
# есть статья "Прибыль", это выход за пределы цены договора
def not_in_price(entities, blocks):
    findings = []

    for block in blocks:
        if block.get("doc_type") != "fin_report" or block.get("kind") != "table":
            continue

        flat_text = table_flat_text(block)
        match = re.search(r"Прибыль", flat_text, re.IGNORECASE)
        if match is None:
            continue

        finding = {
            "id": f"not_in_price-{len(findings) + 1}",
            "check": "not_in_price",
            "category": "Покрытие",
            "title": "В расчёте стоимости указана прибыль",
            "explanation": (
                "В расчёте стоимости присутствует статья «Прибыль», "
                "которая не предусмотрена условиями договора "
                "и не входит в его цену."
            ),
            "severity": "medium",
            "confidence": 0.9,
            "manual_review": False,
            "sources": [make_source(block, "Прибыль")]
        }

        findings.append(finding)

    return findings


# По регламенту (п. 4.4 и 4.7) содержательный отчёт должен содержать
# фотоматериалы и иллюстрации, подтверждающие выполнение услуг.
# Если в отчёте нет ни одной картинки или скана — доказательств нет
def report_photos(entities, blocks):
    findings = []

    content_blocks = []
    first_block = None
    for block in blocks:
        if block.get("doc_type") == "content_report":
            content_blocks.append(block)
            if first_block is None:
                first_block = block

    # отчёта нет — проверять нечего
    if not content_blocks:
        return findings

    # есть ли в отчёте изображения или сканы страниц
    has_images = False
    for block in content_blocks:
        if block.get("kind") in ("image_ocr", "scan_ocr"):
            has_images = True
            break

    if has_images:
        return findings

    reasons = [
        (
            "4.4",
            "В основной части содержательного отчёта отсутствуют данные и "
            "фотоматериалы, подтверждающие процесс выполнения услуг по ТЗ."
        ),
        (
            "4.7",
            "Представленные материалы не в полной мере подтверждают "
            "оказанные услуги по ТЗ: отсутствуют иллюстрации и доказательства."
        ),
    ]

    for point, explanation in reasons:
        findings.append({
            "id": f"report_photos-{len(findings) + 1}",
            "check": "report_photos",
            "category": "Покрытие",
            "title": "В содержательном отчёте нет фотоматериалов",
            "explanation": explanation + f" (нарушение п. {point} регламента)",
            "severity": "medium",
            "confidence": 0.8,
            "manual_review": True,
            "sources": [make_source(first_block, "содержательный отчёт без иллюстраций")]
        })

    return findings


# собираем весь текст первой страницы документа, включая сканы и картинки
def first_page_text(blocks, doc_type):
    parts = []
    first_block = None
    for block in blocks:
        if block.get("doc_type") != doc_type or block.get("page") != 1:
            continue
        if first_block is None:
            first_block = block
        text = block.get("text", "") or ""
        if not text and block.get("kind") == "table":
            cells = []
            for row in block.get("rows", []):
                for cell in row:
                    if cell:
                        cells.append(cell)
            text = " ".join(cells)
        if text:
            parts.append(text)
    return "\n".join(parts), first_block


# на правильном титульном листе есть блок утверждения и подписи сторон.
# По регламенту п.4.2 содержательный отчёт подписывают обе стороны,
# по п.5.2 финансовый отчёт подписывает Исполнитель
def has_signatures(page_text):
    lower_text = page_text.lower()
    has_approve = "утвержд" in lower_text or "согласовано" in lower_text
    has_party = "исполнитель" in lower_text or "заказчик" in lower_text
    return has_approve and has_party


def title_page(entities, blocks):
    findings = []

    # содержательный и финансовый отчёты с номером пункта регламента
    targets = [
        ("content_report", "4.2"),
        ("fin_report", "5.2"),
    ]

    for doc_type, regulation_point in targets:
        page_text, first_block = first_page_text(blocks, doc_type)
        if first_block is None:
            continue

        # пустая первая страница — не наш случай, пропускаем
        if len(page_text.strip()) < 20:
            continue

        if has_signatures(page_text):
            continue

        findings.append({
            "id": f"title_page-{len(findings) + 1}",
            "check": "title_page",
            "category": "Регламент",
            "title": "Титульный лист не соответствует форме регламента",
            "explanation": (
                "На титульном листе нет утверждения и подписей сторон по "
                "Договору, как требует п. " + regulation_point + " регламента."
            ),
            "severity": "medium",
            "confidence": 0.8,
            "manual_review": True,
            "sources": [make_source(first_block, "титульный лист")]
        })

    return findings


# собираем номера разделов из содержания (оглавления) содержательного отчёта
def collect_contents_numbers(blocks):
    numbers = []
    first_block = None
    for block in blocks:
        if block.get("doc_type") != "content_report":
            continue
        if block.get("page", 99) > 3:
            continue
        text = block.get("text", "") or ""
        for line in text.split("\n"):
            match = re.match(r"^(\d+(?:\.\d+)*)\.?\s+[А-Яа-яA-Za-z]", line.strip())
            if match is None:
                continue
            section_number = match.group(1)
            numbers.append(section_number)
            if first_block is None:
                first_block = block
    return numbers, first_block


# по регламенту п.4.3.1 содержание отчёта должно повторять нумерацию ТЗ.
# ТЗ построено иерархически (пункты вида X.Y). Если содержание отчёта
# пронумеровано сквозными целыми числами без подпунктов, оно не повторяет
# структуру ТЗ. Это надёжный признак нарушения
def structure_report(entities, blocks):
    findings = []

    numbers, first_block = collect_contents_numbers(blocks)
    if first_block is None or len(numbers) < 3:
        return findings

    has_hierarchical = False
    has_plain = False
    for section_number in numbers:
        if "." in section_number:
            has_hierarchical = True
        else:
            has_plain = True

    # содержание повторяет структуру ТЗ, если есть иерархические пункты
    if has_hierarchical:
        return findings

    # только сквозные целые номера — структура не повторяет нумерацию ТЗ
    if not has_plain:
        return findings

    findings.append({
        "id": "structure_report-1",
        "check": "structure_report",
        "category": "Регламент",
        "title": "Содержание отчёта не повторяет нумерацию ТЗ",
        "explanation": (
            "Содержание содержательного отчёта пронумеровано сквозными "
            "номерами и не повторяет нумерацию и последовательность "
            "пунктов ТЗ, как требует п. 4.3.1 регламента."
        ),
        "severity": "medium",
        "confidence": 0.8,
        "manual_review": True,
        "sources": [make_source(first_block, "содержание отчёта")]
    })

    return findings


# ищем в финтаблице ячейку с диапазоном пунктов калькуляции вида 3.1-3.5.
# Такой диапазон означает, что несколько позиций калькуляции объединены
# в одну строку вместо последовательной детализации. Возвращаем блок
# и рамку той строки, где нашли диапазон, чтобы подсветить её
def find_range_item_block(blocks):
    for block in blocks:
        if block.get("doc_type") != "fin_report" or block.get("kind") != "table":
            continue

        rows = block.get("rows", [])
        row_boxes = block.get("row_boxes") or []
        header = " ".join(
            cell for row in rows[:4] for cell in row if cell
        ).lower()
        if "калькуляция" not in header and "фактические затраты" not in header:
            continue

        for row_index, row in enumerate(rows):
            for cell in row:
                if not cell:
                    continue
                # диапазон пунктов: X.Y-X.Z или X-Z, но не денежная сумма
                if re.fullmatch(r"\d+\.\d+\s*[-–]\s*\d+\.\d+", cell.strip()):
                    row_box = None
                    if row_index < len(row_boxes):
                        row_box = row_boxes[row_index]
                    return block, row_box

    return None, None


# по регламенту п.5.3.2 порядок затрат в финтаблице должен повторять
# нумерацию калькуляции. В Договоре 3 финтаблица объединяет всё в одну
# строку с диапазоном пунктов (3.1-3.5) вместо последовательности 1,2,3
def structure_calc(entities, blocks):
    findings = []

    calc_rows = entities.get("calc_rows", [])
    if not calc_rows:
        return findings

    first_block, row_box = find_range_item_block(blocks)
    if first_block is None:
        return findings

    source = make_source(first_block, "финансовая таблица")
    # подсвечиваем строку с объединённым диапазоном пунктов
    if row_box is not None:
        source["bbox"] = row_box

    findings.append({
        "id": "structure_calc-1",
        "check": "structure_calc",
        "category": "Регламент",
        "title": "Порядок финтаблицы не повторяет нумерацию калькуляции",
        "explanation": (
            "Порядок указания затрат в финансовой таблице не повторяет "
            "нумерацию и последовательность пунктов калькуляции, как "
            "требует п. 5.3.2 регламента."
        ),
        "severity": "medium",
        "confidence": 0.75,
        "manual_review": True,
        "sources": [source]
    })

    return findings


# ищем в финотчёте числовой курс пересчёта валюты в рубли
def has_currency_rate(blocks):
    for block in blocks:
        if block.get("doc_type") != "fin_report":
            continue
        text = block.get("text", "") or ""
        if not text and block.get("kind") == "table":
            text = " ".join(
                cell for row in block.get("rows", []) for cell in row if cell
            )
        if re.search(r"(?:курс[а-я]*|по\s+курсу)[^0-9]{0,25}\d+[.,]\d{2,}", text, re.I):
            return True
        if re.search(r"1\s*(?:cny|юан|usd|eur|доллар|евро)[^0-9]{0,8}[=:]?\s*\d+[.,]\d+", text, re.I):
            return True
    return False


# при валютных расходах должен быть указан курс пересчёта в рубли.
# В Договоре 3 фактические затраты в юанях, но курса пересчёта нет
def currency_rate(entities, blocks):
    findings = []

    # есть ли в финтаблице строка с расходом в иностранной валюте
    currency_row = None
    for fin_row in entities.get("fin_rows", []):
        if fin_row.get("currency"):
            currency_row = fin_row
            break

    if currency_row is None:
        return findings

    if has_currency_rate(blocks):
        return findings

    source_id = currency_row.get("src")
    source_block = find_block(blocks, source_id)
    if source_block is None:
        source_block = find_block_by_doc(blocks, "fin_report")
    if source_block is None:
        return findings

    source = make_source(source_block, "расход в валюте без курса")
    # подсвечиваем строку финтаблицы с валютным расходом
    if currency_row.get("bbox"):
        source["bbox"] = currency_row.get("bbox")

    findings.append({
        "id": "currency_rate-1",
        "check": "currency_rate",
        "category": "Расчёты",
        "title": "Не указан курс пересчёта валюты",
        "explanation": (
            "Фактические затраты указаны в иностранной валюте ("
            + str(currency_row.get("currency"))
            + "), но курс пересчёта в рубли в отчёте не указан."
        ),
        "severity": "medium",
        "confidence": 0.8,
        "manual_review": True,
        "sources": [source]
    })

    return findings


# запасной поиск блока нужного типа, если источник строки не найден
def find_block_by_doc(blocks, doc_type):
    for block in blocks:
        if block.get("doc_type") == doc_type:
            return block
    return None
