import json
import sys
from pathlib import Path

from pipeline.pdf_text import extract_pdf_blocks
from pipeline.render import render_pdf_pages


# читает список загруженных PDF-файлов из meta.json,
# сохраняет страницы в PNG (render.py) и собирает все текстовые блоки,
# таблицы и результаты OCR (pdf_text.py) в единый файл blocks.json
def parse_check(check_dir):
    check_dir = Path(check_dir)
    meta_path = check_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    pages_dir = check_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    all_blocks = []

    for doc_info in meta["files"]:
        pdf_path = check_dir / doc_info["file_name"]
        doc_type = doc_info["doc_type"]
        print(f"parse_check: рендер {pdf_path.name} ({doc_type})", flush=True)

        render_pdf_pages(pdf_path, pages_dir, dpi=150)

        print(f"parse_check: разбор блоков {pdf_path.name}", flush=True)
        enable_tables = True
        doc_blocks = extract_pdf_blocks(
            pdf_path,
            doc_type,
            check_dir,
            enable_tables=enable_tables,
        )
        all_blocks.extend(doc_blocks)

    blocks_path = check_dir / "blocks.json"
    blocks_json = json.dumps(all_blocks, ensure_ascii=False, indent=2)
    blocks_path.write_text(blocks_json, encoding="utf-8")
    return blocks_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(
            "Укажите путь к папке проверки: python -m pipeline.parse <dir>"
        )
    upload_folder = Path(sys.argv[1])
    result_path = parse_check(upload_folder)
    print(f"Блоки сохранены в {result_path}")
