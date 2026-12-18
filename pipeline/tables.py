import re

from pipeline.regex_utils import clean_spaces, parse_number


# убираем лишние переносы строк внутри ячеек, сохраняя их позиции по колонкам
def compact_row(raw_row):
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
    return bool(re.match(r"^\d+(?:\.\d+)*\.?$", cell_text.strip()))


# убираем лишнюю точку в конце номера пункта для единообразия в json
def clean_item_num(cell_text):
    return cell_text.strip().rstrip(".")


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

        for raw_row in rows:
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
                calc_rows.append(
                    {
                        "num": item_num,
                        "name": item_name,
                        "unit": item_unit,
                        "qty": normalize_qty(qty_val),
                        "price": price_val,
                        "sum": sum_val,
                        "src": block["id"],
                    }
                )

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

        for raw_row in block.get("rows", []):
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

            act_rows.append(
                {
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
            )

    return act_rows, act_totals


# разбиваем ячейку с реквизитами первичных документов на отдельные записи
def split_primary_docs_cell(docs_raw):
    raw_parts = re.split(
        r";\s*|,\s*(?=(?:[А-ЯA-Z]|п/п|с/ф|акт|счет|счёт|табель|бух|дог))",
        docs_raw,
        flags=re.IGNORECASE,
    )
    docs_list = []
    for part in raw_parts:
        cleaned_part = part.strip()
        if cleaned_part:
            docs_list.append(cleaned_part)

    if not docs_list and docs_raw:
        return [docs_raw]
    return docs_list


# извлекаем строки расходов, ссылки на первичку и итоги из финансового отчета
def parse_fin_tables(blocks):
    fin_rows = []
    fin_totals: dict[str, float | str | None] = {
        "calc_sum": None,
        "fact_sum": None,
        "src": None,
    }

    for block in blocks:
        if block.get("doc_type") != "fin_report" or block.get("kind") != "table":
            continue
        rows = block.get("rows", [])

        header_cells = []
        for header_row in rows[:4]:
            header_cells.append(" ".join(header_row))
        header_low = " ".join(header_cells).lower()

        # берем только основную финансовую таблицу, игнорируя табель и справку фот
        if "калькуляция" not in header_low and "фактические затраты" not in header_low:
            continue

        for raw_row in rows:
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
                continue

            if not is_item_number(compact_cells[0]) or len(compact_cells) < 7:
                continue

            # если первый столбец — "№ п/п", а второй — номер пункта калькуляции, сдвигаем индексы на 1
            offset = (
                1 if len(compact_cells) >= 8 and is_item_number(compact_cells[1]) else 0
            )

            qty_val = parse_number(compact_cells[3 + offset])
            pages_idx = 7 + offset
            contractor_idx = 8 + offset
            pages_list = (
                parse_pages_list(compact_cells[pages_idx])
                if len(compact_cells) > pages_idx
                else []
            )
            contractor_name = (
                compact_cells[contractor_idx]
                if len(compact_cells) > contractor_idx
                else ""
            )

            fin_rows.append(
                {
                    "num": clean_item_num(compact_cells[0 + offset]),
                    "name": compact_cells[1 + offset],
                    "unit": compact_cells[2 + offset],
                    "qty": normalize_qty(qty_val),
                    "calc_sum": parse_number(compact_cells[4 + offset]),
                    "fact_sum": parse_number(compact_cells[6 + offset]),
                    "docs": split_primary_docs_cell(compact_cells[5 + offset]),
                    "pages": pages_list,
                    "contractor": contractor_name,
                    "src": block["id"],
                }
            )

    return fin_rows, fin_totals
