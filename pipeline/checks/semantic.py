"""
Смысловые проверки: эмбеддинги bge-m3 + LLM
Тут tz_coverage: каждый пункт ТЗ раскрыт в содержательном отчете
"""
import os
import re
import json
import numpy as np
import requests
from pathlib import Path

# проверка если ли скачанная модель SentenceTransformer чтобы в след раз использовать только локальную

# Кэш HF лежит в ~/.cache/huggingface/hub, если не задан HF_HOME
hf_home = os.getenv("HF_HOME", str(Path.home() / ".cache" / "huggingface"))
model_cache = Path(hf_home) / "hub" / "models--BAAI--bge-m3"

# Модель уже скачана - работаем офлайн, иначе даём скачать при первом запуске
if model_cache.exists():
    os.environ["HF_HUB_OFFLINE"] = "1"
else:
    print("bge-m3 нет в кэше, скачиваем (нужен интернет, около 2 ГБ)")

from sentence_transformers import SentenceTransformer
from concurrent.futures import ThreadPoolExecutor

from pipeline.llm import ask_llm, llm_available, llm_max_workers

TOP_BLOCKS = 5
SIMIL_THRESHOLD = 0.5
REPORT_KINDS = ["text", "scan_ocr", "image_ocr"]

COVERAGE_PROMPT = """ Ты проверяешь отчет подрядчика по договору. Тебе дают пункт технического задания и несколько фрагментов отчета. Определи, подтверждает ли отчет, что работа по пункту выполнена.

covered:

- yes -- работа описана и есть результат: цифры, даты, скриншоты, ссылки
- partial - пункт упомянут, но результата нет или сделана только часть
- no -- во фрагментах нет ничего про этот пункт.

В evidence укажи id фрагментов, на которые опираешься.
reason -- одно-два предложения по-русский, почему такой ответ.

Отчёт составлен за один месяц. Не требуй объёмов и сроков за весь договор
(например, 140 рассылок, 8 месяцев, 2 формы) — их выполняют за всё время договора.
yes — если в отчёте описана работа по этому пункту в отчётном месяце.

Оглавление, перечень услуг и названия пунктов — это не подтверждение.
yes или partial ставь, только если есть раздел с описанием сделанной работы
(что сделано, результат, скриншоты, цифры). Если пункт только назван — ответ no.

claimed_done — true, если отчёт прямо заявляет, что работу по этому пункту сделали
в отчётном месяце: статус «Готово», «выполнено», «разработал», «провёл».
Если пункт только упоминается или на него ссылаются («на основании шаблона»,
перечень услуг, оглавление) — false

"""

COVERAGE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "coverage",
        "schema": {
            "type": "object",
            "properties": {
                "covered": {"type": "string", "enum": ["yes", "partial", "no"]},
                "evidence": {"type": "array", "items": {"type": "string"}},
                "reason": {"type": "string"},
                "claimed_done": {"type": "boolean"},
            },
            "required": ["covered", "evidence", "reason", "claimed_done"],
        }
    }
}

# функция загрузки модели эмбедингов
emb_model = None

def get_embedding_model():
    global emb_model
    if emb_model is None:
        emb_model = SentenceTransformer('BAAI/bge-m3')
    return emb_model

# собираем блоки-кандидаты для одного пункта ТЗ: сначала блоки с заголовком пункта,
# потом похожие по смыслу, но без повторов
def collect_candidate_blocks(tz_item, report_blocks, report_vectors):
    heading_blocks = find_heading_blocks(tz_item, report_blocks)
    similar_blocks = find_similar_blocks(tz_item["title"], report_blocks, report_vectors)

    canditate_blocks = []
    for block in heading_blocks:
        canditate_blocks.append((block, 1.0))
    for block, score in similar_blocks:
        if block not in heading_blocks:
            canditate_blocks.append((block, score))
    canditate_blocks = canditate_blocks[:TOP_BLOCKS]
    return canditate_blocks, heading_blocks

# шлём запросы к LLM по всем пунктам ТЗ параллельно
# на выходе список ответов в исходном порядке пунктов (где не ответила - None)
def ask_coverage_parallel(coverage_tasks):
    llm_answers = []
    for task in coverage_tasks:
        llm_answers.append(None)

    executor = ThreadPoolExecutor(max_workers=llm_max_workers)
    future_to_index = {}
    for index in range(len(coverage_tasks)):
        tz_item = coverage_tasks[index]["tz_item"]
        canditate_blocks = coverage_tasks[index]["canditate_blocks"]
        future = executor.submit(ask_coverage, tz_item, canditate_blocks)
        future_to_index[future] = index

    for future in future_to_index:
        index = future_to_index[future]
        llm_answers[index] = future.result()

    executor.shutdown()
    return llm_answers

# функия выбора блоков для содержательного отчета

def get_report_blocks(blocks):
    report_blocks = []
    for block in blocks:
        if block["doc_type"] != "content_report":
            continue
        if block["kind"] not in REPORT_KINDS:
            continue
        if len(block.get("text", "").strip()) < 30:
            continue
        if "СОДЕРЖАНИЕ" in block["text"][:200].upper():
            continue
        report_blocks.append(block)
    return report_blocks

# функция поиска одинаковых блоков по векторному растоянию

def find_similar_blocks(item_text, report_blocks, report_vectors):
    model = get_embedding_model()
    item_vector = model.encode(item_text, normalize_embeddings=True)

    # считает косинусную близость

    scores = np.dot(report_vectors, item_vector)
    sort_index = np.argsort(scores)[::-1]

    similar_blocks = []
    for index in sort_index[:TOP_BLOCKS]:
        similar_blocks.append((report_blocks[index], float(scores[index])))
    return similar_blocks

# функция запроса к LLM

def ask_coverage(tz_item, similar_blocks):
    # формируем user prompt
    user_prompt = "Пункт ТЗ " + tz_item["num"] + ". " + tz_item["title"] + "\n"
    user_prompt = user_prompt + tz_item["text"][:1500] + "\n\nФрагменты отчета:\n"
    for block, score in similar_blocks:
        user_prompt = user_prompt + "\n[" + block["id"] + "] " + block["text"][:3000] + "\n"
    try:
        answer = ask_llm(COVERAGE_PROMPT, user_prompt, COVERAGE_FORMAT)
        return json.loads(answer)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, ValueError, KeyError) as error:
        # если LLM недоступна далее решаем только по эмбеддингам
        print("tz_coverage: LLM не ответила", error)
        return None

# функция формирования блока
def make_source(block):
    return {
        "src": block["id"],
        "doc": block["doc"],
        "page": block["page"],
        "quote": block.get("text", "")[:150]
        }

# функция вывода нахождений

def make_findings(tz_item, covered, reason, confidence, source_blocks, llm_reason):
    if covered == "partial":
        title = "Пункт ТЗ " + tz_item["num"] + " подтвержден в отчете частично"
    else:
        title = "Пункт ТЗ " + tz_item["num"] + " не подтвержден в отчете "

    sources = []

    for block in source_blocks:
        sources.append(make_source(block))

    return {
        "check": "tz_coverage",
        "category": "Покрытие ТЗ",
        "title": title,
        "explanation": "<<" + tz_item["title"] + ">>: " + reason,
        "severity": "medium",
        "confidence": confidence,
        "manual_review": True,
        "sources": sources,
        "llm_reason": llm_reason
    }

# функция поиска блоков заголовков

def find_heading_blocks(tz_item, report_blocks):
    title_words = tz_item["title"].lower().split()
    title_start = " ".join(title_words[:2])
    found_blocks = []
    for block in report_blocks:
        clean_text = " ".join(block["text"].lower().split())
        if tz_item["num"] in clean_text and title_start in clean_text:
            found_blocks.append(block)
    return found_blocks

# функция нормализации

def normalize(text):
    return " ".join(text.lower().split())

# поиск строки акта по названию

def find_act_number(tz_item, entities):
    title = normalize(tz_item["title"])
    for act_row in entities.get("act_rows", []):
        if normalize(str(act_row.get("name", ""))) == title:
            return str(act_row.get("num", ""))
    return None

# функция проверки факта по строке акта

def is_claimed_in_act(tz_item, entities):
    act_number = find_act_number(tz_item, entities)
    if act_number is None:
        return False
    for act_row in entities.get("act_rows", []):
        row_number = str(act_row.get("num", ""))
        if row_number != act_number and not row_number.startswith(act_number + "."):
            continue
        fact = act_row.get("fact") or {}
        if fact.get("qty"):
            return True
    return False


# основная функция tz_coverage

def tz_coverage(entities, blocks):
    findings = []
    tz_items = entities.get("tz_items", [])
    report_blocks = get_report_blocks(blocks)
    if not tz_items or not report_blocks:
        print("tz_coverage: нет пунктов ТЗ или содержательного отчета, пропускаем")
        return findings

    # проверяем доступность LLM один раз
    use_llm = llm_available()
    if not use_llm:
        print("tz_coverage: LLM недоступна, работаем без нее")
    # словарь id -> блок чтобы по id из ответа LLM найти страницу и текст

    block_by_id = {}
    for block in blocks:
        block_by_id[block["id"]] = block

    # эмбеддинги отчета считает один раз на все пункты ТЗ

    report_texts = []
    for block in report_blocks:
        report_texts.append(block["text"])
    report_vectors = get_embedding_model().encode(report_texts, normalize_embeddings=True)
    coverage_tasks = []
    for tz_item in tz_items:
        canditate_blocks, heading_blocks = collect_candidate_blocks(
            tz_item, report_blocks, report_vectors
        )
        task = {
            "tz_item": tz_item,
            "canditate_blocks": canditate_blocks,
            "has_heading": len(heading_blocks) > 0,
            "claimed_in_act": is_claimed_in_act(tz_item, entities),
            "tz_block": block_by_id.get(tz_item["src"]),
        }
        coverage_tasks.append(task)

    # если LLM доступна, опрашиваем все пункты разом, иначе оставляем ответы пустыми
    if use_llm:
        llm_answers = ask_coverage_parallel(coverage_tasks)
    else:
        llm_answers = []
        for task in coverage_tasks:
            llm_answers.append(None)

    # по готовым ответам решаем по правилам, порядок пунктов сохраняем
    for index in range(len(coverage_tasks)):
        task = coverage_tasks[index]
        tz_item = task["tz_item"]
        has_heading = task["has_heading"]
        claimed_in_act = task["claimed_in_act"]
        tz_block = task["tz_block"]
        llm_answer = llm_answers[index]
        llm_reason = None

        # если llm не отвечает
        if llm_answer is None:
            # без LLM замечание если в отчете нет раздела с заголовком пункта
            if not claimed_in_act or has_heading:
                continue
            covered = "no"
            reason = "в отчете нет раздела " + tz_item["num"] + " (проверено без LLM)"
            confidence = 0.6
            evidence_blocks = []

        else:
            covered = llm_answer["covered"]

            # Замечание ставим только по пунктам, заявленным в акте: для них
            # подрядчик обязан показать работу в отчёте. Пункты вне акта
            # (например, весь договор или другой период) не трогаем — это
            # убирает шум на комплектах без разобранного акта
            if not claimed_in_act:
                continue

            # и только если модель уверенно говорит "не подтверждено":
            # при "partial"/"yes" заголовок мог не распознаться OCR,
            # а работа в отчёте описана
            if covered != "no":
                continue

            if not has_heading:
                reason = "в отчете нет раздела " + tz_item["num"] + ", хотя работа заявлена в акте"
            else:
                reason = "раздел есть, но работа по пункту не описана"

            llm_reason = llm_answer["reason"]
            confidence = 0.8

            evidence_blocks = []
            for block_id in llm_answer["evidence"]:
                if block_id in block_by_id:
                    evidence_blocks.append(block_by_id[block_id])

        # первым источником ставим сам пункт ТЗ в договоре
        source_blocks = []
        if tz_block is not None:
            source_blocks.append(tz_block)
        for block in evidence_blocks:
            source_blocks.append(block)

        if not source_blocks:
            continue
        findings.append(make_findings(tz_item, covered, reason, confidence, source_blocks, llm_reason))

    return findings

# функция проверки что пункты ТЗ идут один за другим


def structure_tz(entities, blocks):
    findings = []
    tz_items = entities.get("tz_items", [])
    report_blocks = get_report_blocks(blocks)
    if not tz_items or not report_blocks:
        print("structure_tz: нет пунктов ТЗ или содержательного отчета, пропускаем")
        return findings

    # Для каждого пункта ТЗ ищем, где в отчете стоит его заголовок
    found_items = []
    for tz_item in tz_items:
        heading_blocks = find_heading_blocks(tz_item, report_blocks)
        if not heading_blocks:
            continue   # раздела нет - это уже ловит tz_coverage
        heading = heading_blocks[0]
        found_items.append({
            "tz_item": tz_item,
            "block": heading,
            "position": report_blocks.index(heading),   # место в отчете по порядку
        })

    # tz_items идут в порядке ТЗ, значит и места в отчете должны расти
    previous = None
    for current in found_items:
        if previous is not None and current["position"] < previous["position"]:
            current_num = current["tz_item"]["num"]
            previous_num = previous["tz_item"]["num"]
            findings.append({
                "check": "structure_tz",
                "category": "Структура отчёта",
                "title": "Раздел " + current_num + " стоит раньше раздела " + previous_num,
                "explanation": "В ТЗ пункт " + previous_num + " идёт перед " + current_num
                               + ", а в отчёте наоборот. Разделы отчёта должны повторять нумерацию ТЗ",
                "severity": "low",
                "confidence": 0.7,
                "manual_review": True,
                "sources": [make_source(current["block"]), make_source(previous["block"])],
            })
        previous = current

    return findings


## Проверка совпадения количества в акте с совпадением в количестве в отчете

COUNT_BLOCKS = 10   # для подсчёта нужно больше фрагментов, чем для покрытия

COUNT_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "count",
        "schema": {
            "type": "object",
            "properties": {
                "count": {"type": ["integer", "null"]},
                "evidence": {"type": "array", "items": {"type": "string"}},
                "reason": {"type": "string"},
            },
            "required": ["count", "evidence", "reason"],
        },
    },
}

PROMPT_FOR_COUNT = """Ты проверяешь отчёт подрядчика за месяц.
Тебе дают название работы из акта и фрагменты отчёта с id.
Посчитай, сколько отдельных единиц этой работы (например, рассылок или писем) реально описано в отчёте:
с датой, темой или результатом. Оглавление и общие фразы вроде «выполнены рассылки» не считаются.
Если по фрагментам посчитать нельзя, верни count = null.
В evidence перечисли id фрагментов, где описаны эти единицы. reason - одно-два предложения."""


def ask_count(act_row, candidate_blocks):
    user_prompt = "Работа из акта: " + act_row["name"] + "\n\nФрагменты отчёта:\n"
    for block, score in candidate_blocks:
        user_prompt = user_prompt + "[" + block["id"] + "] " + block["text"][:1500] + "\n\n"

    answer = ask_llm(PROMPT_FOR_COUNT, user_prompt, COUNT_FORMAT)
    if answer is None:
        return None
    try:
        return json.loads(answer)
    except json.JSONDecodeError:
        print("qty_consistency: LLM вернула не JSON")
        return None


def get_fact_qty(act_row):
    fact = act_row.get("fact") or {}
    return fact.get("qty")


def qty_consistency(entities, blocks):
    findings = []
    act_rows = entities.get("act_rows", [])
    report_blocks = get_report_blocks(blocks)
    if not act_rows or not report_blocks:
        print("qty_consistency: нет строк акта или отчета, пропускаем")
        return findings
    if not llm_available():
        print("qty_consistency: LLM недоступна, пропускаем")
        return findings

    block_by_id = {}
    for block in blocks:
        block_by_id[block["id"]] = block

    report_texts = []
    for block in report_blocks:
        report_texts.append(block["text"])
    report_vectors = get_embedding_model().encode(report_texts, normalize_embeddings=True)

    for act_row in act_rows:
        act_qty = get_fact_qty(act_row)
        # штучные работы: 1 месяц поддержки или 1 план считать нечего
        if act_qty is None or act_qty < 2:
            continue

        similar_blocks = find_similar_blocks(act_row["name"], report_blocks, report_vectors)
        candidate_blocks = similar_blocks[:COUNT_BLOCKS]

        answer = ask_count(act_row, candidate_blocks)
        if answer is None or answer["count"] is None:
            continue

        report_qty = answer["count"]
        if report_qty >= act_qty:
            continue

        # Требуем существенного расхождения: модель может недосчитать
        # одну-две единицы. Замечание только если подтверждено меньше 70%.
        # Это убирает пограничные ложные срабатывания на принятом комплекте
        if report_qty >= act_qty * 0.7:
            continue

        # первым источником строка акта, потом фрагменты отчета
        sources = []
        act_block = block_by_id.get(act_row.get("src"))
        if act_block is not None:
            sources.append(make_source(act_block))
        for block_id in answer["evidence"][:3]:
            if block_id in block_by_id:
                sources.append(make_source(block_by_id[block_id]))

        findings.append({
            "check": "qty_consistency",
            "category": "Количество",
            "title": "В акте " + str(act_qty) + ", в отчёте подтверждено " + str(report_qty),
            "explanation": "«" + act_row["name"] + "» (строка " + str(act_row.get("num")) + " акта): в акте указано "
                           + str(act_qty) + ", а в содержательном отчёте описано только " + str(report_qty),
            "severity": "high",
            "confidence": 0.7,
            "manual_review": True,
            "sources": sources,
            "llm_reason": answer["reason"],
        })

    return findings


# # проверка руками: python -m pipeline.checks.semantic data/uploads/<check_id>
if __name__ == "__main__":
    import sys

    check_folder = sys.argv[1]
    with open(check_folder + "/entities.json", encoding="utf-8") as entities_file:
        entities = json.load(entities_file)
    with open(check_folder + "/blocks.json", encoding="utf-8") as blocks_file:
        blocks = json.load(blocks_file)



    result = tz_coverage(entities, blocks)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("Замечаний:", len(result))

    with open(check_folder + "/findings.json", "w", encoding="utf-8") as findings_file:
        json.dump(result, findings_file, ensure_ascii=False, indent=2)










CALC_MATCH_PROMPT = """Ты сверяешь УПД с калькуляцией договора. Калькуляция содержит
несколько детальных позиций (наименование, единица измерения, количество, сумма).

Определи, детализирован ли УПД так же по позициям, или он обобщает всё
в одну-две строки. Если в УПД перечислены те же позиции, что в калькуляции
(например аренда, конфигурации, сборы), то все признаки true.
Ставь признак false только если УПД обобщает услуги в одну позицию
вместо детализации по калькуляции.

Признаки:
- names_match: наименования услуг в УПД совпадают с позициями калькуляции
- units_match: единицы измерения в УПД совпадают с калькуляцией
- qty_match: количество в УПД совпадает с количеством по позициям
- sums_match: суммы в УПД разбиты по позициям так же, как в калькуляции

reason — одно-два предложения по-русски."""

CALC_MATCH_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "calc_match",
        "schema": {
            "type": "object",
            "properties": {
                "names_match": {"type": "boolean"},
                "units_match": {"type": "boolean"},
                "qty_match": {"type": "boolean"},
                "sums_match": {"type": "boolean"},
                "reason": {"type": "string"},
            },
            "required": ["names_match", "units_match", "qty_match", "sums_match", "reason"],
        },
    },
}

# для каждого признака своё замечание: заказчик разметил их отдельно
CALC_MATCH_ASPECTS = [
    ("names_match", "Наименования услуг в УПД не соответствуют калькуляции"),
    ("units_match", "Единицы измерения в УПД не соответствуют калькуляции"),
    ("qty_match", "Количество услуг в УПД не соответствует калькуляции"),
    ("sums_match", "Суммы в УПД не соответствуют разбивке калькуляции"),
]


# денежная сумма в ячейке: число с копейками через запятую или точку
def cell_has_money(cell):
    return bool(re.search(r"\d[\d\s\u00a0]{2,}[.,]\d{2}\b", cell))


# ищем в таблице акта строку с позицией услуги: длинное наименование
# и денежная сумма в той же строке. Возвращаем bbox этой строки для рамки
def find_item_row_box(block):
    rows = block.get("rows", [])
    row_boxes = block.get("row_boxes") or []
    for row_index, row in enumerate(rows):
        cells = [cell for cell in row if cell]
        if len(cells) < 2:
            continue
        has_name = False
        has_money = False
        for cell in cells:
            if len(cell) > 15 and re.search(r"[А-Яа-я]", cell):
                has_name = True
            if cell_has_money(cell):
                has_money = True
        if has_name and has_money:
            if row_index < len(row_boxes):
                return row_boxes[row_index]
            return None
    return None


# собираем текст позиций из таблиц акта или УПД для сравнения с калькуляцией.
# Источником для рамки берём таблицу, где реально перечислены услуги
# (длинное наименование плюс сумма), а не первую таблицу-шапку документа
def get_act_tables_text(blocks):
    parts = []
    source_block = None
    source_row_box = None

    for block in blocks:
        if block.get("doc_type") != "act" or block.get("kind") != "table":
            continue

        for row in block.get("rows", []):
            for cell in row:
                if cell and len(cell) > 3:
                    parts.append(cell)

        # таблица с позициями услуг — лучший источник для подсветки
        if source_block is None or source_row_box is None:
            item_box = find_item_row_box(block)
            if item_box is not None:
                source_block = block
                source_row_box = item_box

    # если таблицу позиций не нашли, берём первую таблицу как запасной вариант
    if source_block is None:
        for block in blocks:
            if block.get("doc_type") == "act" and block.get("kind") == "table":
                source_block = block
                break

    return "\n".join(parts), source_block, source_row_box


# проверяем, что приложен именно УПД: только для него сверяем детализацию
# с калькуляцией. Обычный акт устроен иначе и не сравнивается так
def act_is_upd(blocks):
    for block in blocks:
        if block.get("doc_type") != "act":
            continue
        text = block.get("text", "") or ""
        if block.get("kind") == "table":
            parts = []
            for row in block.get("rows", []):
                for cell in row:
                    if cell:
                        parts.append(cell)
            text = " ".join(parts)
        lower_text = text.lower()
        if "упд" in lower_text or "универсальный передаточный" in lower_text:
            return True
    return False


# короткое описание позиций калькуляции для сравнения
def get_calc_text(entities):
    lines = []
    for calc_row in entities.get("calc_rows", []):
        line = (
            str(calc_row.get("num")) + ". " + str(calc_row.get("name"))
            + " | ед: " + str(calc_row.get("unit"))
            + " | кол-во: " + str(calc_row.get("qty"))
            + " | сумма: " + str(calc_row.get("sum"))
        )
        lines.append(line)
    return "\n".join(lines)


# Сверяем перечень услуг в УПД с калькуляцией договора через LLM.
# В Договоре 3 УПД обобщает всё в одну позицию вместо детализации
def calc_match(entities, blocks):
    findings = []

    calc_rows = entities.get("calc_rows", [])
    if not calc_rows:
        print("calc_match: нет калькуляции, пропускаем")
        return findings

    if not llm_available():
        print("calc_match: LLM недоступна, пропускаем")
        return findings

    # сверяем с калькуляцией только УПД: обычный акт имеет другую структуру
    if not act_is_upd(blocks):
        print("calc_match: приложен не УПД, пропускаем")
        return findings

    act_text, act_block, act_row_box = get_act_tables_text(blocks)
    if act_block is None or len(act_text) < 40:
        print("calc_match: нет таблиц акта/УПД, пропускаем")
        return findings

    calc_text = get_calc_text(entities)
    user_prompt = "КАЛЬКУЛЯЦИЯ:\n" + calc_text + "\n\nУПД/АКТ:\n" + act_text[:4000]

    answer = ask_llm(CALC_MATCH_PROMPT, user_prompt, CALC_MATCH_FORMAT)
    if answer is None:
        return findings

    try:
        result = json.loads(answer)
    except json.JSONDecodeError:
        print("calc_match: LLM вернула не JSON")
        return findings

    # отдельное замечание на каждый признак, который не совпал с калькуляцией
    for aspect_key, aspect_title in CALC_MATCH_ASPECTS:
        if result.get(aspect_key) is not False:
            continue

        source = make_source(act_block)
        # подсвечиваем строку с позицией услуги, а не всю таблицу-шапку
        if act_row_box is not None:
            source["bbox"] = act_row_box

        findings.append({
            "check": "calc_match",
            "category": "Покрытие",
            "title": aspect_title,
            "explanation": (
                aspect_title + ". "
                "Перечень услуг в УПД не повторяет позиции калькуляции договора."
            ),
            "severity": "medium",
            "confidence": 0.7,
            "manual_review": True,
            "sources": [source],
            "llm_reason": result.get("reason"),
        })

    return findings


# нормализуем номер документа: приводим похожие при OCR символы к единому виду,
# убираем пробелы и дефисы, но сохраняем количество символов
def normalize_doc_number(number):
    upper_number = str(number).upper().replace(" ", "").replace("-", "")
    replace_map = {"O": "0", "О": "0", "З": "3", "C": "С", "S": "С", "K": "К"}
    result = ""
    for char in upper_number:
        result += replace_map.get(char, char)
    return result


# достаём номер табеля из реквизитов финтаблицы.
# Берём только настоящий номер документа с буквами и дефисом (00ЗК-000003),
# а не дату. Если у табеля в таблице нет явного номера, сравнивать нечего
def get_table_timesheet_number(entities):
    for fin_row in entities.get("fin_rows", []):
        for doc_ref in fin_row.get("docs", []):
            if "табель" not in doc_ref.lower():
                continue
            # номер содержит буквы и дефис, например 00ЗК- 000003.
            # После "табель" может идти "учета рабочего времени", пропускаем его
            cleaned = re.sub(r"уч[её]та\s+рабочего\s+времени", " ", doc_ref, flags=re.IGNORECASE)
            match = re.search(
                r"табель[^0-9A-ZА-Я№]*№?\s*([0-9OОСЗ3]*[A-ZА-Я]+[0-9OОСЗ3A-ZА-Я]*\s*-\s*[0-9OОСЗ3A-ZА-Я]+)",
                cleaned,
                re.IGNORECASE
            )
            if match:
                return match.group(1).strip()
    return None


# ищем источник для привязки замечания к финтаблице
def find_fin_table_block(blocks):
    for block in blocks:
        if block.get("doc_type") == "fin_report" and block.get("kind") == "table":
            return block
    return None


# Сверяем номер табеля из финтаблицы с номером на самом табеле, прочитанным
# по картинке через зрение. OCR таблицы искажает номер, поэтому сравниваем
# после нормализации. В Договоре 2 в финтаблице указан неверный номер табеля
def timesheet_vision(entities, blocks):
    findings = []

    if not llm_available():
        print("timesheet_vision: LLM недоступна, пропускаем")
        return findings

    table_number = get_table_timesheet_number(entities)
    if table_number is None:
        print("timesheet_vision: номер табеля в финтаблице не найден")
        return findings

    from pipeline.vision import read_timesheet_number
    check_dir = entities.get("_check_dir")
    if not check_dir:
        print("timesheet_vision: не передан путь к комплекту")
        return findings

    real_number = read_timesheet_number(check_dir, blocks)
    if real_number is None:
        print("timesheet_vision: номер табеля по картинке не прочитан")
        return findings

    if normalize_doc_number(table_number) == normalize_doc_number(real_number):
        return findings

    table_block = find_fin_table_block(blocks)
    if table_block is None:
        return findings

    findings.append({
        "check": "ref_requisites",
        "category": "Реквизиты и ссылки",
        "title": "Номер табеля в финтаблице не совпадает с табелем",
        "explanation": (
            "В финансовой таблице указан номер табеля " + str(table_number)
            + ", а на самом табеле номер " + str(real_number) + "."
        ),
        "severity": "medium",
        "confidence": 0.7,
        "manual_review": True,
        "sources": [make_source(table_block)],
        "llm_reason": "номер табеля прочитан по изображению страницы",
    })

    return findings
