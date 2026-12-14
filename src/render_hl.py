"""
Реализация рисования рамки для подсвечивания ошибок
"""

from io import BytesIO
from PIL import Image, ImageDraw

DPI = 150

# функция рисования рамки

def draw_box(png_path, hl):
    # hl приходит строкой x0, y0, x1, y1
    img = Image.open(png_path).convert("RGB")
    if hl:
        parts = hl.split(',')
        scale = DPI / 72
        x0 = float(parts[0]) * scale
        y0 = float(parts[1]) * scale
        x1 = float(parts[2]) * scale
        y1 = float(parts[3]) * scale
        draw = ImageDraw.Draw(img)
        draw.rectangle([x0 - 4, y0 - 4, x1 + 4, y1 + 4], outline="red", width=4)

    buffer = BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    return buffer

