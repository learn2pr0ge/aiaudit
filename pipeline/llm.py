"""
Файл функций взаимодействия с LLM
"""

import requests
from dotenv import load_dotenv
import os
import json

load_dotenv()
url = os.environ.get("LLM_URL")

# функция запроса к LLM
def ask_llm(system_prompt, user_prompt, response_format=None):
    data = {
        "model": "amd/Qwen3.8-27B-Quark-AWQ-INT4-W4A16",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        "max_tokens": 16384,
        "temperature": 0,
        "chat_template_kwargs": {"enable_thinking": False}
    }
    if response_format is not None:
        data["response_format"] = response_format

    response = requests.post(url, json=data)
    final_response = response.json()["choices"][0]["message"]["content"]
    return final_response

# функция извлечения полей

PROMPT_FOR_EXTRACT = """
Ты извлекаешь поля из текста бухгалтерского документа. Бери значения только из текста, ничего не придумывай. Если поля нет в тексте, верни null. Даты и суммы переписывай как в тексте без пересчета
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
    except (json.decoder.JSONDecodeError, KeyError) as error:
        print("extract_fields: не получилось", error)
        empty_result = {}
        for field in fields:
            empty_result[field] = None
        return empty_result

