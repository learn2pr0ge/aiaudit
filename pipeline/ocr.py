# Модуль переводит изображение в оттенки серого, при необходимости увеличивает мелкий шрифт,
# увеличивает контраст и передает в Tesseract, после чего мы получаем готовый текст для дальнейших проверок
import io
from pathlib import Path
import shutil
import pytesseract
from PIL import Image, ImageOps

# Если tesseract не прописан в PATH, находим его в стандартной папке

if not shutil.which("tesseract"):
    for path in (Path("/usr/bin/tesseract"), Path("/usr/local/bin/tesseract")):
        if path.exists():
            pytesseract.pytesseract.tesseract_cmd = str(path)
            break


def prepare_image_for_ocr(image):
    grey_image = ImageOps.grayscale(image)

    if grey_image.width < 1200:
        new_width = grey_image.width * 2
        new_height = grey_image.height * 2
        grey_image = grey_image.resize(
            (new_width, new_height), Image.Resampling.BICUBIC
        )

    return ImageOps.autocontrast(grey_image, cutoff=2)


def recognize_image_bytes(image_bytes, psm_mode=6):
    raw_image = Image.open(io.BytesIO(image_bytes))
    clean_image = prepare_image_for_ocr(raw_image)
    tesseract_config = f"--psm {psm_mode}"
    recognize_text = pytesseract.image_to_string(
        clean_image, lang="rus+eng", config=tesseract_config
    )
    return recognize_text.strip()


