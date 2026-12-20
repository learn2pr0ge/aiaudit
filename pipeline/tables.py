import re

from pipeline.regex_utils import clean_spaces, parse_number


# убираем лишние переносы строк внутри ячеек, сохраняя их позиции по колонкам
def compact_row(raw_row):
    if not raw_row:
        return []
    compact_cells = []
    for cell in raw_row:
        compact_cells.append(clean_spaces(cell))
    return compact_cells


# отбрасываем пустые ячейки, чтобы удобно искать слова в шапках и строках итогов
def get_non_empty_cells(compact_cells):
    filled_cells = []
    for cell in compact_cells:
        if cell:
            filled_cells.append(cell)
    return filled_cells


# проверяем, что ячейка содержит номер пункта вида 1, 1., 4.1 или 7.1.3
def is_item_number(cell_text):
    cleaned_text = str(cell_text or "").strip()
    return bool(re.match(r"^\d+(?:\.\d+)*\.?$", cleaned_text))


# убираем лишнюю точку в конце номера пункта для единообразия в json
def clean_item_num(cell_text):
    return str(cell_text or "").strip().rstrip(".")


# отсеиваем служебную строку с номерами столбцов (1, 2, 3, 4...), чтобы она не попала в услуги
def is_column_index_row(compact_cells):
    filled_cells = get_non_empty_cells(compact_cells)
    if len(filled_cells) < 4:
        return False
    return filled_cells[:4] == ["1", "2", "3", "4"]


# превращаем диапазон страниц вида '3-5, 7' в список чисел [3, 4, 5, 7]
def parse_pages_list(raw_pages):
    page_numbers = []
    parts = re.split(r"[,;]", str(raw_pages))

    for part in parts:
        cleaned_part = part.strip()
        range_match = re.match(r"^(\d+)\s*[-–]\s*(\d+)$", cleaned_part)
        if range_match:
            start_page = int(range_match.group(1))
            end_page = int(range_match.group(2))
            for page_num in range(start_page, end_page + 1):
                page_numbers.append(page_num)
        elif cleaned_part.isdigit():
            page_numbers.append(int(cleaned_part))

    return page_numbers


# вытаскиваем все числа из списка ячеек (нужно для строк итогов)
def extract_row_numbers(cells):
    numbers = []
    for cell in cells:
        parsed_val = parse_number(cell)
        if parsed_val is not None:
            numbers.append(parsed_val)
    return numbers


# превращаем 0.0 или 5.0 в целое число 0 или 5, если дробной части нет
def normalize_qty(qty_value):
    if qty_value is not None and qty_value.is_integer():
        return int(qty_value)
    return qty_value


# извлекаем эталонные строки сметы и итоговую сумму из калькуляции договора
def parse_calculation_tables(blocks):
    calc_rows = []
    calc_total: dict[str, float | str | None] = {"sum": None, "src": None}
    in_calc = False

    for block in blocks:
        if block.get("doc_type") != "contract" or block.get("kind") != "table":
            continue
        rows = block.get("rows", [])
        if not rows:
            continue

        header_cells = []
        for header_row in rows[:3]:
            header_cells.append(" ".join(header_row))
        flat_header = " ".join(header_cells).lower()

        if "наименование" in flat_header and (
            "цена" in flat_header or "стоимость" in flat_header
        ):
            # не забираем пустой шаблон акта из приложения в конце договора
            if "предусмотрено договором" in flat_header:
                in_calc = False
                continue
            in_calc = True
        elif not in_calc:
            continue

        calc_row_boxes = block.get("row_boxes") or []

        for row_index, raw_row in enumerate(rows):
            compact_cells = compact_row(raw_row)
            if is_column_index_row(compact_cells):
                continue

            filled_cells = get_non_empty_cells(compact_cells)
            if not filled_cells:
                continue

            first_cell_low = filled_cells[0].lower()
            if first_cell_low.startswith("итого"):
                row_numbers = extract_row_numbers(filled_cells[1:])
                if row_numbers:
                    calc_total = {"sum": row_numbers[-1], "src": block["id"]}
                in_calc = False
                continue

            # пропускаем заголовки разделов без цены и количества
            if not is_item_number(filled_cells[0]) or len(filled_cells) < 5:
                continue

            item_num = clean_item_num(filled_cells[0])
            item_name = filled_cells[1]
            item_unit = filled_cells[2]
            qty_val = parse_number(filled_cells[3])
            price_val = parse_number(filled_cells[4])
            sum_val = parse_number(filled_cells[5]) if len(filled_cells) > 5 else None

            if qty_val is not None and price_val is not None:
                calc_row = {
                    "num": item_num,
                    "name": item_name,
                    "unit": item_unit,
                    "qty": normalize_qty(qty_val),
                    "price": price_val,
                    "sum": sum_val,
                    "src": block["id"],
                }
                if row_index < len(calc_row_boxes):
                    calc_row["bbox"] = calc_row_boxes[row_index]
                calc_rows.append(calc_row)

    return calc_rows, calc_total


# извлекаем плановые и фактические строки услуг из акта сдачи-приемки
def parse_act_tables(blocks):
    act_rows = []
    act_totals: dict[str, float | str | None] = {
        "plan": None,
        "fact": None,
        "unconfirmed": None,
        "src": None,
    }

    for block in blocks:
        if block.get("doc_type") != "act" or block.get("kind") != "table":
            continue

        act_row_boxes = block.get("row_boxes") or []

        for row_index, raw_row in enumerate(block.get("rows", [])):
            compact_cells = compact_row(raw_row)
            if is_column_index_row(compact_cells):
                continue

            filled_cells = get_non_empty_cells(compact_cells)
            if not filled_cells:
                continue

            row_text_low = " ".join(filled_cells).lower()

            if "всего" in row_text_low:
                row_numbers = extract_row_numbers(filled_cells)
                if len(row_numbers) >= 2:
                    act_totals["plan"] = row_numbers[0]
                    act_totals["fact"] = row_numbers[1]
                    act_totals["src"] = block["id"]
                continue

            if "неподтвержден" in row_text_low or "неподтверждён" in row_text_low:
                row_numbers = extract_row_numbers(filled_cells)
                if row_numbers:
                    act_totals["unconfirmed"] = row_numbers[-1]
                    act_totals["src"] = block["id"]
                continue

            if row_text_low.startswith("итого") or "итого:" in row_text_low:
                row_numbers = extract_row_numbers(filled_cells)
                if len(row_numbers) >= 2:
                    if act_totals["plan"] is None:
                        act_totals["plan"] = row_numbers[0]
                    act_totals["fact"] = row_numbers[-1]
                    act_totals["src"] = block["id"]
                elif len(row_numbers) == 1 and act_totals["fact"] is None:
                    act_totals["fact"] = row_numbers[0]
                    act_totals["src"] = block["id"]
                continue

            # в стандартной таблице акта 9 колонок (номер, название, ед., 3 плана, 3 факта)
            if not is_item_number(compact_cells[0]) or len(compact_cells) < 9:
                continue

            plan_qty = parse_number(compact_cells[3])
            plan_price = parse_number(compact_cells[4])
            plan_sum = parse_number(compact_cells[5])
            fact_qty = parse_number(compact_cells[6])
            fact_price = parse_number(compact_cells[7])
            fact_sum = parse_number(compact_cells[8])

            # пропускаем группировочные названия разделов без цифр
            if (
                plan_qty is None
                and plan_sum is None
                and fact_qty is None
                and fact_sum is None
            ):
                continue

            act_row = {
                "num": clean_item_num(compact_cells[0]),
                "name": compact_cells[1],
                "unit": compact_cells[2],
                "plan": {
                    "qty": normalize_qty(plan_qty),
                    "price": plan_price,
                    "sum": plan_sum,
                },
                "fact": {
                    "qty": normalize_qty(fact_qty),
                    "price": fact_price,
                    "sum": fact_sum,
                },
                "src": block["id"],
            }
            if row_index < len(act_row_boxes):
                act_row["bbox"] = act_row_boxes[row_index]
            act_rows.append(act_row)

    if not act_rows and act_totals["fact"] is None:
        act_rows, act_totals = parse_upd_act_fallback(blocks, act_rows, act_totals)
    return act_rows, act_totals


def _is_upd_document(blocks):
    for block in blocks:
        if block.get("doc_type") != "act":
            continue
        text_low = str(block.get("text") or "").lower().replace("ё", "е")
        if "упд" in text_low or "универсальный передаточный документ" in text_low:
            return True
        for raw_row in block.get("rows") or []:
            row_low = " ".join(compact_row(raw_row)).lower().replace("ё", "е")
            if "упд" in row_low or "передаточный документ" in row_low:
                return True
    return False


def _extract_upd_totals_from_text(text, block_id, act_totals):
    flat_text = clean_spaces(text)
    flat_low = flat_text.lower().replace("ё", "е")
    if "всего к оплате" not in flat_low and not flat_low.startswith("итого"):
        return

    money_matches = re.findall(r"\d[\d\s]*[.,]\d{2}", flat_text)
    if not money_matches:
        return

    amount = parse_number(money_matches[-1])
    if amount is not None and act_totals["fact"] is None:
        act_totals["fact"] = amount
        act_totals["src"] = block_id


def _reconstruct_rows_from_text_blocks(act_blocks, y_tolerance=6.0):
    # Группируем текстовые блоки по страницам и строкам (по координате y0)
    pages = {}
    for block in act_blocks:
        if block.get("kind") != "text":
            continue
        bbox = block.get("bbox")
        text = clean_spaces(block.get("text"))
        if not bbox or len(bbox) < 4 or not text:
            continue
        page_num = block.get("page", 1)
        pages.setdefault(page_num, []).append((bbox[1], bbox[0], text, block["id"]))

    reconstructed = []
    for page_num in sorted(pages):
        items = sorted(pages[page_num], key=lambda item: (item[0], item[1]))
        current_y = None
        current_row = []

        for y0, x0, text, block_id in items:
            if current_y is None or abs(y0 - current_y) <= y_tolerance:
                if current_y is None:
                    current_y = y0
                current_row.append((x0, text, block_id))
            else:
                current_row.sort(key=lambda cell: cell[0])
                reconstructed.append(
                    ([cell[1] for cell in current_row], current_row[0][2])
                )
                current_y = y0
                current_row = [(x0, text, block_id)]

        if current_row:
            current_row.sort(key=lambda cell: cell[0])
            reconstructed.append(([cell[1] for cell in current_row], current_row[0][2]))

    return reconstructed


def _parse_upd_text_row(cells, block_id, row_index):
    flat_row = " ".join(cells)
    row_low = flat_row.lower().replace("ё", "е")

    if "всего к оплате" in row_low or row_low.startswith("итого"):
        return None
    if "стоимость товаров" in row_low or "налоговая ставка" in row_low:
        return None

    money_matches = re.findall(r"\d[\d\s]*[.,]\d{2}", flat_row)
    if len(money_matches) < 2:
        return None

    sum_val = parse_number(money_matches[-1])
    if sum_val is None:
        return None

    # Берём самую длинную текстовую ячейку как наименование услуги
    name_val = ""
    for cell in cells:
        cell_low = cell.lower()
        if "без акциза" in cell_low or re.fullmatch(r"[\d\s.,%×x-]+", cell_low):
            continue
        if len(cell) > len(name_val):
            name_val = cell

    if not name_val:
        return None

    unit_match = re.search(
        r"(усл\.?\s*ед\.?|кв\.?\s*м\.?|шт\.?|услуг[аи]?|компл\.?|мероприят\w*)",
        flat_row,
        flags=re.IGNORECASE,
    )
    unit_val = clean_spaces(unit_match.group(1)) if unit_match else ""

    qty_val = None
    if unit_match:
        after_unit = flat_row[unit_match.end() :]
        qty_match = re.match(r"\s*(\d+(?:[.,]\d+)?)", after_unit)
        if qty_match:
            qty_val = parse_number(qty_match.group(1))

    # price оставляем None, т.к. в УПД цена указана без НДС, а итог — с НДС
    return {
        "num": str(row_index),
        "name": name_val,
        "unit": unit_val,
        "plan": {"qty": None, "price": None, "sum": None},
        "fact": {
            "qty": normalize_qty(qty_val),
            "price": None,
            "sum": sum_val,
        },
        "src": block_id,
    }


def parse_upd_act_fallback(blocks, act_rows, act_totals):
    act_blocks = [b for b in blocks if b.get("doc_type") == "act"]
    if not _is_upd_document(act_blocks):
        return act_rows, act_totals

    # 1. Пробуем забрать строки из табличных блоков УПД (если они есть)
    for block in act_blocks:
        if block.get("kind") != "table":
            continue
        rows = block.get("rows") or []
        for row_idx, raw_row in enumerate(rows):
            compact_cells = compact_row(raw_row)
            if is_column_index_row(compact_cells):
                continue
            filled_cells = get_non_empty_cells(compact_cells)
            if not filled_cells:
                continue

            row_low = " ".join(filled_cells).lower().replace("ё", "е")
            if "всего к оплате" in row_low or row_low.startswith("итого"):
                nums = extract_row_numbers(filled_cells)
                if nums and act_totals["fact"] is None:
                    act_totals["fact"] = nums[-1]
                    act_totals["src"] = block["id"]
                continue

            nums = extract_row_numbers(filled_cells)
            if len(filled_cells) >= 3 and len(nums) >= 2:
                name_cell = (
                    filled_cells[1]
                    if is_item_number(filled_cells[0])
                    else filled_cells[0]
                )
                unit_cell = filled_cells[2] if is_item_number(filled_cells[0]) else ""
                qty_val = nums[0]
                price_val = nums[-2] if len(nums) >= 3 else None
                sum_val = nums[-1]
                act_rows.append(
                    {
                        "num": (
                            clean_item_num(filled_cells[0])
                            if is_item_number(filled_cells[0])
                            else str(row_idx + 1)
                        ),
                        "name": name_cell,
                        "unit": unit_cell,
                        "plan": {"qty": None, "price": None, "sum": None},
                        "fact": {
                            "qty": normalize_qty(qty_val),
                            "price": price_val,
                            "sum": sum_val,
                        },
                        "src": block["id"],
                    }
                )

    # 2. Если таблиц нет, собираем строки из текстовых блоков
    if not act_rows and act_totals["fact"] is None:
        text_rows = _reconstruct_rows_from_text_blocks(act_blocks)
        for cells, block_id in text_rows:
            row_text = " ".join(cells)
            _extract_upd_totals_from_text(row_text, block_id, act_totals)
            parsed_row = _parse_upd_text_row(cells, block_id, len(act_rows) + 1)
            if parsed_row is not None:
                act_rows.append(parsed_row)

    # 3. Запасной поиск итога в одном текстовом блоке
    if act_totals["fact"] is None:
        for block in act_blocks:
            if block.get("kind") == "text":
                _extract_upd_totals_from_text(
                    str(block.get("text") or ""),
                    block["id"],
                    act_totals,
                )

    return act_rows, act_totals


# разбиваем ячейку с реквизитами первичных документов на отдельные записи
def split_primary_docs_cell(docs_raw):
    raw_text = str(docs_raw or "").strip()
    if not raw_text:
        return []
    raw_parts = re.split(
        r";\s*|,\s*(?=(?:[А-ЯA-Z]|п/п|с/ф|упд|акт|счет|счёт|табель|т-13|бух|дог))",
        raw_text,
        flags=re.IGNORECASE,
    )
    docs_list = []
    for part in raw_parts:
        cleaned_part = part.strip()
        if cleaned_part:
            docs_list.append(cleaned_part)

    if not docs_list:
        return [raw_text]
    return docs_list


# ячейка с реквизитами первички — это длинный текст со ссылками на документы.
# Она служит якорем: слева от неё калькуляция, справа фактические затраты
def looks_like_docs_cell(cell):
    if len(cell) < 15:
        return False
    lower_cell = cell.lower()
    keywords = [
        "договор",
        "счет",
        "счёт",
        "с/ф",
        "с\\ф",
        "п/п",
        "п\\п",
        "акт",
        "табель",
        "бух",
        "справка",
        "поручение",
        "приложение",
    ]
    for keyword in keywords:
        if keyword in lower_cell:
            return True
    return False


# ищем индекс ячейки с реквизитами первички в строке таблицы
def find_docs_index(compact_cells):
    for index in range(len(compact_cells)):
        if looks_like_docs_cell(compact_cells[index]):
            return index
    return None


# ячейка-страница: номер страницы или диапазон вида '3-19'
def is_pages_cell(cell):
    cleaned = cell.strip()
    if not cleaned:
        return False
    return bool(re.fullmatch(r"\d+(?:\s*[-–]\s*\d+)?", cleaned))


# денежная сумма — число с копейками: через запятую (175000,00)
# или через дефис как в платёжках (123 546-00)
def is_money_cell(cell):
    has_comma = "," in cell
    # дефис перед копейками: рублёвая часть минимум из трёх цифр,
    # чтобы не спутать с диапазоном страниц вида "3-19"
    has_dash_kopecks = bool(re.search(r"\d{3}-\d{2}\b", cell))
    if not has_comma and not has_dash_kopecks:
        return False
    return parse_number(cell) is not None


# ячейка целиком число или номер пункта (а не текст с цифрами внутри).
# parse_number слишком жадный и достаёт цифру даже из названия услуги,
# поэтому наименование от чисел отличаем отдельно
def is_number_like_cell(cell):
    cleaned = cell.strip().replace(" ", "").replace("\xa0", "")
    if not cleaned:
        return False
    if is_item_number(cell):
        return True
    return bool(re.fullmatch(r"\d+(?:[.,]\d+)?", cleaned))


# слева от реквизитов лежат наименование, единица измерения,
# количество и стоимость по калькуляции
def parse_calc_part(compact_cells, docs_index):
    name = ""
    unit = ""
    qty_value = None
    calc_sum = None

    for index in range(1, docs_index):
        cell = compact_cells[index]
        if not cell:
            continue

        # денежная ячейка — это стоимость калькуляции (берём последнюю)
        if is_money_cell(cell):
            calc_sum = parse_number(cell)
            continue

        # номер пункта калькуляции (например "1" или "3.1-3.5") пропускаем
        if not name and is_item_number(cell):
            continue
        if not name and re.fullmatch(
            r"\d+(?:\.\d+)*\s*[-–]\s*\d+(?:\.\d+)*", cell.strip()
        ):
            continue

        number_value = None
        if is_number_like_cell(cell):
            number_value = parse_number(cell)

        # наименование — первая длинная текстовая ячейка
        if not name and number_value is None and len(cell) > 4:
            name = cell
            continue

        # после наименования короткая текстовая ячейка — единица измерения
        if name and not unit and number_value is None:
            unit = cell
            continue

        # число после наименования — количество
        if name and qty_value is None and number_value is not None:
            qty_value = number_value

    return name, unit, qty_value, calc_sum


# определяем валюту суммы по обозначению в ячейке (юани, доллары, евро).
# Нужно, чтобы поймать расходы не в рублях без указания курса
def detect_currency(cell):
    upper_cell = cell.upper()
    if "CNY" in upper_cell or "ЮАН" in upper_cell or "¥" in cell:
        return "CNY"
    if "USD" in upper_cell or "$" in cell:
        return "USD"
    if "EUR" in upper_cell or "€" in cell:
        return "EUR"
    return None


# справа от реквизитов идут фактическая сумма, страница отчёта и соисполнитель.
# Количество факт тоже бывает справа, но оно без копеек, а сумма — с копейками
def parse_fact_part(compact_cells, docs_index):
    fact_sum = None
    fact_currency = None
    pages_list = []

    for index in range(docs_index + 1, len(compact_cells)):
        cell = compact_cells[index]
        if not cell:
            continue

        if fact_sum is None and is_money_cell(cell):
            fact_sum = parse_number(cell)
            fact_currency = detect_currency(cell)
            continue

        # страница идёт после фактической суммы
        if fact_sum is not None and not pages_list and is_pages_cell(cell):
            pages_list = parse_pages_list(cell)

    return fact_sum, fact_currency, pages_list


# разбираем одну строку финтаблицы, опираясь на колонку реквизитов как якорь.
# Так одинаково работают форматы с 9 и с 12 колонками (договоры 1 и 3)
def parse_fin_row(compact_cells, block_id):
    docs_index = find_docs_index(compact_cells)
    if docs_index is None:
        return None

    item_num = clean_item_num(compact_cells[0])
    name, unit, qty_value, calc_sum = parse_calc_part(compact_cells, docs_index)
    fact_sum, fact_currency, pages_list = parse_fact_part(compact_cells, docs_index)

    return {
        "num": item_num,
        "name": name,
        "unit": unit,
        "qty": normalize_qty(qty_value),
        "calc_sum": calc_sum,
        "fact_sum": fact_sum,
        "currency": fact_currency,
        "docs": split_primary_docs_cell(compact_cells[docs_index]),
        "pages": pages_list,
        "contractor": "",
        "src": block_id,
    }


# строка-позиция финтаблицы: есть номер пункта (в первой или второй ячейке)
# и есть денежная сумма. Подпункты Д3 имеют номер во второй колонке
def is_expense_row(filled_cells):
    if len(filled_cells) < 2:
        return False

    has_item_number = is_item_number(filled_cells[0]) or is_item_number(filled_cells[1])
    if not has_item_number:
        return False

    for cell in filled_cells:
        if is_money_cell(cell):
            return True
    return False


# извлекаем строки расходов, ссылки на первичку и итоги из финансового отчета
def parse_fin_tables(blocks):
    fin_rows = []
    fin_totals: dict[str, float | str | None] = {
        "calc_sum": None,
        "fact_sum": None,
        "src": None,
    }

    # считаем строки-пункты в таблице, чтобы понять, всё ли мы извлекли.
    # Если извлекли не все строки, итогам доверять нельзя
    expected_item_rows = 0

    for block in blocks:
        if block.get("doc_type") != "fin_report" or block.get("kind") != "table":
            continue
        rows = block.get("rows", [])

        header_cells = []
        for header_row in rows[:4]:
            header_cells.append(" ".join(compact_row(header_row)))
        header_low = " ".join(header_cells).lower()

        # берем только основную финансовую таблицу, игнорируя табель и справку фот
        if "калькуляция" not in header_low and "фактические затраты" not in header_low:
            continue

        row_boxes = block.get("row_boxes") or []

        for row_index, raw_row in enumerate(rows):
            compact_cells = compact_row(raw_row)
            if is_column_index_row(compact_cells):
                continue

            filled_cells = get_non_empty_cells(compact_cells)
            if not filled_cells:
                continue

            first_cell_low = filled_cells[0].lower()
            if first_cell_low.startswith("итого"):
                row_numbers = extract_row_numbers(filled_cells[1:])
                if len(row_numbers) >= 2:
                    fin_totals = {
                        "calc_sum": row_numbers[0],
                        "fact_sum": row_numbers[1],
                        "src": block["id"],
                    }
                elif len(row_numbers) == 1 and fin_totals["fact_sum"] is None:
                    fin_totals = {
                        "calc_sum": fin_totals["calc_sum"],
                        "fact_sum": row_numbers[0],
                        "src": block["id"],
                    }
                continue

            # Строка-позиция: начинается с номера пункта и содержит сумму.
            # Так считаем и подпункты, где номер стоит во второй колонке —
            # это нужно, чтобы понять, всё ли мы извлекли
            if is_expense_row(filled_cells):
                expected_item_rows += 1

            # строка расхода начинается с номера пункта и содержит реквизиты первички
            if not is_item_number(compact_cells[0]):
                continue

            fin_row = parse_fin_row(compact_cells, block["id"])
            if fin_row is not None:
                # рамка именно этой строки, чтобы подсветить её, а не всю таблицу
                if row_index < len(row_boxes):
                    fin_row["bbox"] = row_boxes[row_index]
                fin_rows.append(fin_row)

    # помечаем, что таблица разобрана полностью: число строк сошлось.
    # Без этого arith_total не должен сравнивать неполную сумму с итогом
    fin_totals["complete"] = len(fin_rows) > 0 and len(fin_rows) == expected_item_rows

    return fin_rows, fin_totals
