from pathlib import Path

import pymupdf

from pipeline.ocr import recognize_image_bytes


# проверяет, попадают ли координаты текстового блока внутрь рамок какой-либо таблицы на странице,
# чтобы текст из ячеек не дублировался дважды
def is_box_inside_any_table(text_box, table_boxes):
    tolerance = 3.0
    for table_box in table_boxes:
        left_ok = text_box[0] >= table_box[0] - tolerance
        top_ok = text_box[1] >= table_box[1] - tolerance
        right_ok = text_box[2] <= table_box[2] + tolerance
        bottom_ok = text_box[3] <= table_box[3] + tolerance
        if left_ok and top_ok and right_ok and bottom_ok:
            return True
    return False


# проходит по всем ячейкам таблицы, заменяет переносы строк (\n) на обычные пробелы, а пустые значения (None) - на пустую строку ("")
def clean_table_rows(raw_rows):
    cleaned_rows = []
    for row in raw_rows:
        cleaned_row = []
        for cell in row:
            if cell is None:
                cleaned_row.append("")
            else:
                cleaned_row.append((cell or "").replace("\n", " ").strip())
        cleaned_rows.append(cleaned_row)
    return cleaned_rows


# ищет таблицу, извлекает строки, очищает ячейки и сохраняет координаты + словарь с основными хар-ми таблицы
# ищет таблицу, извлекает строки, очищает ячейки и сохраняет координаты + словарь с основными хар-ми таблицы
def extract_page_tables(
    page,
    file_stem,
    doc_name,
    doc_type,
    page_num,
    enable_tables=True,
    pdf_path=None,
    page_idx=None,
    isolate_tables=False,
):
    table_blocks = []
    table_boxes = []
    if not enable_tables:
        return table_blocks, table_boxes

    if isolate_tables and pdf_path is not None and page_idx is not None:
        raw_tables = _find_tables_in_subprocess(pdf_path, page_idx)
        if raw_tables is None:
            return table_blocks, table_boxes
        for table_index, item in enumerate(raw_tables):
            raw_rows = item.get("rows") or []
            if len(raw_rows) < 2:
                continue
            cleaned_rows = clean_table_rows(raw_rows)
            raw_bbox = tuple(float(c) for c in item["bbox"])
            rounded_box = [round(c, 1) for c in raw_bbox]
            table_boxes.append(raw_bbox)

            # рамки строк из подпроцесса, округляем так же
            row_boxes = []
            for box in item.get("row_boxes") or []:
                if box is None:
                    row_boxes.append(None)
                else:
                    row_boxes.append([round(float(c), 1) for c in box])

            table_blocks.append(
                {
                    "id": f"{file_stem}:{page_num}:t{table_index}",
                    "doc": doc_name,
                    "doc_type": doc_type,
                    "page": page_num,
                    "kind": "table",
                    "bbox": rounded_box,
                    "rows": cleaned_rows,
                    "row_boxes": row_boxes,
                }
            )
        return table_blocks, table_boxes

    try:
        found_tables = page.find_tables()
    except Exception as exc:
        print(f"pdf_text: {doc_name} стр. {page_num}: find_tables пропущен ({exc})")
        return table_blocks, table_boxes

    for table_index, table in enumerate(found_tables.tables):
        try:
            raw_rows = table.extract()
        except Exception as exc:
            print(
                f"pdf_text: {doc_name} стр. {page_num} таблица {table_index}: "
                f"extract пропущен ({exc})"
            )
            continue
        if not raw_rows or len(raw_rows) < 2:
            continue

        cleaned_rows = clean_table_rows(raw_rows)
        raw_bbox = tuple(float(coord) for coord in table.bbox)
        rounded_box = [round(coord, 1) for coord in raw_bbox]
        table_boxes.append(raw_bbox)

        # запоминаем рамку каждой строки таблицы, чтобы потом подсветить
        # конкретную строку, а не всю таблицу целиком
        row_boxes = extract_row_boxes(table)

        table_blocks.append(
            {
                "id": f"{file_stem}:{page_num}:t{table_index}",
                "doc": doc_name,
                "doc_type": doc_type,
                "page": page_num,
                "kind": "table",
                "bbox": rounded_box,
                "rows": cleaned_rows,
                "row_boxes": row_boxes,
            }
        )

    return table_blocks, table_boxes


# собираем рамки отдельных строк таблицы в координатах PDF
def extract_row_boxes(table):
    row_boxes = []
    for row in table.rows:
        if row.bbox is None:
            row_boxes.append(None)
            continue
        row_boxes.append([round(float(coord), 1) for coord in row.bbox])
    return row_boxes


# находит все картинки на странице, измеряет реальный размер, прогоняет через recognize_image_bytes
# и возвращает словарь с основными хар-ми изображения
def extract_page_images(
    pdf_doc, page, file_stem, doc_name, doc_type, page_num, images_dir
):
    image_blocks = []
    image_counter = 0

    for image_info in page.get_images(full=True):
        xref = image_info[0]
        image_rects = page.get_image_rects(xref)
        if not image_rects:
            continue
        first_rect = image_rects[0]
        rect_width = first_rect.x1 - first_rect.x0
        rect_height = first_rect.y1 - first_rect.y0

        # отсекаем мелкие иконки, подписи и печати на полях
        if rect_width < 150 or rect_height < 100:
            continue

        extracted = pdf_doc.extract_image(xref)
        image_bytes = extracted["image"]
        image_ext = extracted["ext"]

        image_counter += 1
        image_name = f"{file_stem}_{page_num}_{image_counter}.{image_ext}"
        image_path = images_dir / image_name
        image_path.write_bytes(image_bytes)

        ocr_text = recognize_image_bytes(image_bytes, psm_mode=6)
        rounded_box = [
            round(first_rect.x0, 1),
            round(first_rect.y0, 1),
            round(first_rect.x1, 1),
            round(first_rect.y1, 1),
        ]

        image_blocks.append(
            {
                "id": f"{file_stem}:{page_num}:i{image_counter}",
                "doc": doc_name,
                "doc_type": doc_type,
                "page": page_num,
                "kind": "image_ocr",
                "bbox": rounded_box,
                "image": f"images/{image_name}",
                "text": ocr_text,
            }
        )

    return image_blocks


# открывает PDF и проходит по страницам: если это скан - отправляет целиком в ocr.py
# если есть текстовый слой - достает таблицы (extract_page_tables), обычный текст и картинки (extract_page_images)
def extract_pdf_blocks(pdf_path, doc_type, check_dir, enable_tables=True):
    pdf_path = Path(pdf_path)
    check_dir = Path(check_dir)
    doc_name = pdf_path.name
    file_stem = pdf_path.stem
    images_dir = check_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    all_blocks = []

    pdf_doc = pymupdf.open(pdf_path)
    try:
        for page_idx in range(len(pdf_doc)):
            page = pdf_doc[page_idx]
            page_num = page_idx + 1
            native_text = str(page.get_text("text")).strip()

            if len(native_text) < 50:
                pixmap = page.get_pixmap(dpi=200)
                ocr_text = recognize_image_bytes(pixmap.tobytes("png"), psm_mode=6)
                page_rect = page.rect
                all_blocks.append(
                    {
                        "id": f"{file_stem}:{page_num}:s0",
                        "doc": doc_name,
                        "doc_type": doc_type,
                        "page": page_num,
                        "kind": "scan_ocr",
                        "bbox": [
                            round(float(page_rect.x0), 1),
                            round(float(page_rect.y0), 1),
                            round(float(page_rect.x1), 1),
                            round(float(page_rect.y1), 1),
                        ],
                        "text": ocr_text,
                    }
                )
                continue

            if enable_tables:
                table_blocks, table_boxes = extract_page_tables(
                    page,
                    file_stem,
                    doc_name,
                    doc_type,
                    page_num,
                    enable_tables=enable_tables,
                    pdf_path=pdf_path,
                    page_idx=page_idx,
                    isolate_tables=(doc_type in {"contract", "act"}),
                )
            else:
                table_blocks, table_boxes = [], []
            all_blocks.extend(table_blocks)

            text_block_index = 0
            for raw_block in page.get_text("blocks"):
                if raw_block[6] != 0:
                    continue

                block_text = str(raw_block[4]).strip()
                if not block_text:
                    continue

                text_box = (raw_block[0], raw_block[1], raw_block[2], raw_block[3])
                if is_box_inside_any_table(text_box, table_boxes):
                    continue

                rounded_text_box = [round(float(coord), 1) for coord in text_box]
                all_blocks.append(
                    {
                        "id": f"{file_stem}:{page_num}:b{text_block_index}",
                        "doc": doc_name,
                        "doc_type": doc_type,
                        "page": page_num,
                        "kind": "text",
                        "bbox": rounded_text_box,
                        "text": block_text,
                    }
                )
                text_block_index += 1

            image_blocks = extract_page_images(
                pdf_doc, page, file_stem, doc_name, doc_type, page_num, images_dir
            )
            all_blocks.extend(image_blocks)
    finally:
        pdf_doc.close()

    return all_blocks


import json
import os
import shutil
import subprocess
import sys


def get_python_executable():
    # под uwsgi sys.executable указывает на бинарник uwsgi, а не на python,
    # поэтому надёжно определяем настоящий интерпретатор python
    if sys.executable and "python" in os.path.basename(sys.executable).lower():
        return sys.executable

    prefix_python = os.path.join(sys.prefix, "bin", "python3")
    if os.path.exists(prefix_python):
        return prefix_python

    found = shutil.which("python3") or shutil.which("python")
    if found:
        return found

    return None


def _find_tables_in_subprocess(pdf_path, page_idx, timeout_sec=15):
    python_executable = get_python_executable()
    if python_executable is None:
        print("pdf_text: не найден интерпретатор python для разбора таблиц")
        return None

    code = (
        "import json, sys, pymupdf; "
        "doc = pymupdf.open(sys.argv[1]); "
        "page = doc[int(sys.argv[2])]; "
        "ft = page.find_tables(); "
        "out = [{'bbox': list(t.bbox), 'rows': t.extract(), "
        "'row_boxes': [list(r.bbox) if r.bbox else None for r in t.rows]} "
        "for t in ft.tables]; "
        "print(json.dumps(out, ensure_ascii=False)); "
        "doc.close()"
    )
    try:
        proc = subprocess.run(
            [python_executable, "-B", "-c", code, str(pdf_path), str(page_idx)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired:
        print(f"pdf_text: {pdf_path.name} стр. {page_idx + 1}: find_tables timeout")
        return None

    if proc.returncode != 0:
        print(
            f"pdf_text: {pdf_path.name} стр. {page_idx + 1}: "
            f"find_tables crash (code={proc.returncode})"
        )
        return None

    try:
        return json.loads(proc.stdout.strip() or "[]")
    except json.JSONDecodeError:
        return None
