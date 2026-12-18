FROM python:3.14.10-slim
WORKDIR /home/aiaudit
RUN apt-get update && apt-get install -y \
    gcc libc6-dev \
    tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
COPY .env .
RUN pip install --no-cache-dir -r /home/aiaudit/requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
COPY . /home/aiaudit
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-m3')"
CMD ["uwsgi", "--ini", "uwsgi.ini"]


