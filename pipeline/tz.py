import re

from pipeline.regex_utils import clean_spaces, month_to_num


# проверяем, начинается ли блок с заголовка "Техническое задание"
def is_tz_start(lower_text):
    return lower_text.startswith("техническое задание")


# проверяем, началось ли Приложение № 2 (Калькуляция), где сбор тз нужно остановить
def is_tz_end(lower_text):
    return (
        lower_text.startswith("приложение № 2")
        or lower_text.startswith("приложение №2")
        or lower_text.startswith("калькуляция")
    )


# проверяем, что таблица относится к калькуляции (ее не нужно забирать в пункты тз)
def is_calc_table(rows):
    header_parts = []
    for header_row in rows[:3]:
        header_parts.append(" ".join(header_row))
    header_low = " ".join(header_parts).lower()
    return "наименование" in header_low and (
        "цена" in header_low or "стоимость" in header_low
    )


# склеиваем номер пункта со следующей строкой, если pymupdf перенес их на разные строки
def join_broken_item_numbers(block_text):
    return re.sub(r"(?m)^(\d+(?:\.\d+)*\.?)\s*\n\s*", r"\1 ", block_text)


# извлекаем структурированные пункты тз из текстовых и табличных блоков договора
def extract_tz_items(blocks):
    tz_items = []
    current_item = None
    in_tz = False

    item_pattern = re.compile(r"^(\d+(?:\.\d+)*)(?:\.\s+|\.(?=[А-ЯЁA-Z])|\s+)(.+)$")

    for block in blocks:
        if block.get("doc_type") != "contract":
            continue

        if block.get("kind") == "text":
            block_text = block.get("text", "")
            lower_text = block_text.lower().strip()

            if not in_tz and is_tz_start(lower_text):
                in_tz = True
            elif in_tz and is_tz_end(lower_text):
                break

            if not in_tz:
                continue

            normalized_text = join_broken_item_numbers(block_text)
            for raw_line in normalized_text.splitlines():
                cleaned_line = clean_spaces(raw_line)
                if not cleaned_line:
                    continue

                # пропускаем колонтитулы страниц вида "19 Конфиденциально"
                if re.match(
                    r"^\d+\s+Конфиденциально$", cleaned_line, flags=re.IGNORECASE
                ):
                    continue

                item_match = item_pattern.match(cleaned_line)
                if not item_match:
                    if current_item is not None:
                        current_item["text"] = clean_spaces(
                            current_item["text"] + " " + cleaned_line
                        )
                    continue

                item_num = item_match.group(1)
                item_rest = item_match.group(2)

                # не принимаем год в начале строки (например, "2025 г.") за номер пункта
                if len(item_num) == 4 and item_num.startswith("20"):
                    if current_item is not None:
                        current_item["text"] = clean_spaces(
                            current_item["text"] + " " + cleaned_line
                        )
                    continue

                # не принимаем число из даты (например, "30 декабря 2026 года") за номер пункта
                first_word = item_rest.split(" ", 1)[0]
                if "." not in item_num and month_to_num(first_word) is not None:
                    # не принимаем обычные числа без точки больше 20 (например, "100 Гб в месяц...") за номер раздела ТЗ
                    if "." not in item_num and int(item_num) > 20:
                        if current_item is not None:
                            current_item["text"] = clean_spaces(
                                current_item["text"] + " " + cleaned_line
                            )
                        continue

                if current_item is not None:
                    tz_items.append(current_item)

                is_heading = item_num.count(".") <= 1 and len(item_rest) < 120
                current_item = {
                    "num": item_num,
                    "title": item_rest if is_heading else "",
                    "text": item_rest,
                    "src": block["id"],
                }

        elif in_tz and block.get("kind") == "table":
            rows = block.get("rows", [])
            if is_calc_table(rows):
                break

            if current_item is not None:
                tz_items.append(current_item)
                current_item = None

            for raw_row in rows:
                if len(raw_row) < 2:
                    continue
                cell_num = clean_spaces(str(raw_row[0])).rstrip(".")
                cell_text = clean_spaces(str(raw_row[1]))

                if (
                    re.fullmatch(r"\d+(?:\.\d+)*", cell_num)
                    and len(cell_text) > 3
                    and "итого" not in cell_text.lower()
                ):
                    tz_items.append(
                        {
                            "num": cell_num,
                            "title": cell_text if len(cell_text) < 120 else "",
                            "text": cell_text,
                            "src": block["id"],
                        }
                    )

    if current_item is not None:
        tz_items.append(current_item)

    return tz_items
