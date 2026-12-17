"""
Файл функций взаимодействия с LLM
"""

import requests
from dotenv import load_dotenv
import os
import json
from requests.adapters import HTTPAdapter


load_dotenv()
url = os.environ.get("LLM_URL")
llm_max_workers = int(os.environ.get("LLM_MAX_WORKERS", "6"))
llm_timeout = int(os.environ.get("LLM_TIMEOUT", "120"))

session = requests.Session()
adapter = HTTPAdapter(pool_connections=llm_max_workers, pool_maxsize=llm_max_workers)
session.mount("http://", adapter)
session.mount("https://", adapter)
# функция проверки доступности LLM

def llm_available():
    models_url = url.replace("/chat/completions", "/models")
    try:
        response = session.get(models_url, timeout=10)
        return response.status_code == 200
    except requests.RequestException:
        return False




# функция запроса к LLM
def ask_llm(system_prompt, user_prompt, response_format=None):
    data = {
        "model": "amd/Qwen3.8-27B-Quark-AWQ-INT4-W4A16",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "max_tokens": 2048,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False}
    }
    if response_format is not None:
        data["response_format"] = response_format
    try:
        response = session.post(url, json=data, timeout=llm_timeout)
        response.raise_for_status()
    except requests.RequestException as error:
        print("LLM не ответила:", error)
        return None
    final_response = response.json()["choices"][0]["message"]["content"]
    return final_response

# функция извлечения полей

PROMPT_FOR_EXTRACT = """
Ты извлекаешь поля из текста бухгалтерского документа.

Правила:
- Бери значения только из текста. Ничего не придумывай и не угадывай.
- Если поля нет в тексте, верни null.
- Ничего не пересчитывай и не меняй формат дат: бери как в тексте.
- Суммы пиши без валюты, с пробелами и запятой как в тексте, например 612 816,94.
- Текст может быть после OCR и с ошибками: латинские буквы вместо русских,
  Ns или N вместо №, 0 вместо О. Исправляй такие ошибки только в номерах и датах.
- Если в тексте несколько сумм, бери ту, что подходит под описание поля.
- Для каждого поля строго следуй его описанию.
- В конце цифр года убирай г. если есть
- Диапазон дат формата dd--mm-yyyy. Возвращай как dd--mm-yyyy - dd--mm-yyyy (пример 01.10.2025 - 31.10.2025)
- Даты формата месяц год возвращай как месяц год. (пример ноябрь 2025)
"""

def extract_fields(text, fields):
    # fields - словарь: имя поля -> описание для модели
    # собираем JSON-схему: каждое поле это строка или null
    propert = {}
    for field in fields:
        propert[field] = {
            "type": ["string", "null"],
            "description": fields[field],
        }

    schema = {
        "type": "object",
        "properties": propert,
        "required": list(fields.keys())
    }
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": "fields", "schema": schema},
    }

    try:
        answer = ask_llm(PROMPT_FOR_EXTRACT,text, response_format)
        return json.loads(answer)
    except (json.decoder.JSONDecodeError, KeyError, TypeError) as error:
        print("extract_fields: не получилось", error)
        empty_result = {}
        for field in fields:
            empty_result[field] = None
        return empty_result


