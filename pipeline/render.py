# Функция нарезает каждую страницу pdf на отдельные png-картинки с номерами страниц в названии,
# чтобы сайт мог показать пользователю место ошибки с красной рамкой

import pymupdf


def render_pdf_pages(pdf_path, pages_dir, dpi=150):
    pages_dir.mkdir(parents=True, exist_ok=True)
    pdf_doc = pymupdf.open(pdf_path)
    file_stem = pdf_path.stem
    saved_paths = []

    for page_idx in range(len(pdf_doc)):
        page = pdf_doc[page_idx]
        page_index = page_idx + 1
        image_name = f"{file_stem}_{page_index}.png"
        image_path = pages_dir / image_name
        pixmap = page.get_pixmap(dpi=dpi)
        pixmap.save(str(image_path))
        saved_paths.append(f"pages/{image_name}")

    return saved_paths


