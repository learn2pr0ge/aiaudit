import re


def _build_block_index(blocks):
    index = {}
    for block in blocks or []:
        if isinstance(block, dict) and block.get("id"):
            index[block["id"]] = block
    return index


def _make_source(source_id, block_index, quote=""):
    block = block_index.get(source_id) if source_id else None
    if block:
        return {
            "src": source_id,
            "doc": block.get("doc", ""),
            "page": block.get("page", 1),
            "quote": str(quote),
        }
    return None


def _norm_unit(unit):
    return re.sub(r"[\s.]+", "", str(unit or "").lower().replace("ё", "е"))


def act_vs_calc_structure(entities, blocks):
    """Проверяет соответствие состава и единиц измерения акта/УПД Калькуляции."""
    findings = []
    calc_rows = entities.get("calc_rows") or []
    act_rows = entities.get("act_rows") or []
    if not calc_rows or not act_rows:
        return findings

    block_index = _build_block_index(blocks)

    # Кейс УПД/акта, где несколько позиций калькуляции схлопнуты в одну обобщённую строку
    if len(calc_rows) > 1 and len(act_rows) == 1:
        act_row = act_rows[0]
        calc_units = sorted(
            {str(r.get("unit") or "").strip() for r in calc_rows if r.get("unit")}
        )
        act_unit = str(act_row.get("unit") or "").strip()

        act_src = _make_source(act_row.get("src"), block_index, act_row.get("name", ""))
        calc_src = _make_source(
            calc_rows[0].get("src"), block_index, calc_rows[0].get("name", "")
        )
        sources = [s for s in (act_src, calc_src) if s]

        findings.append(
            {
                "id": "act_vs_calc_structure-1",
                "check": "act_vs_calc_structure",
                "category": "Структура и реквизиты",
                "title": "Состав и единицы измерения в акте/УПД не соответствуют Калькуляции",
                "explanation": (
                    f"В акте/УПД указана 1 обобщённая позиция («{act_row.get('name', '')}», "
                    f"ед. изм.: «{act_unit or 'не указана'}»), тогда как в Калькуляции "
                    f"{len(calc_rows)} позиций (ед. изм.: {', '.join(calc_units) or '—'})."
                ),
                "severity": "high",
                "confidence": 0.9,
                "manual_review": False,
                "sources": sources,
            }
        )
        return findings

    # Если строк несколько, проверяем совпадение единиц измерения по совпадающим номерам
    calc_by_num = {str(r.get("num") or "").strip(): r for r in calc_rows}
    for act_row in act_rows:
        num = str(act_row.get("num") or "").strip()
        calc_row = calc_by_num.get(num)
        if not calc_row:
            continue
        act_u = _norm_unit(act_row.get("unit"))
        calc_u = _norm_unit(calc_row.get("unit"))
        if act_u and calc_u and act_u != calc_u:
            act_src = _make_source(
                act_row.get("src"), block_index, act_row.get("unit", "")
            )
            calc_src = _make_source(
                calc_row.get("src"), block_index, calc_row.get("unit", "")
            )
            sources = [s for s in (act_src, calc_src) if s]
            findings.append(
                {
                    "id": f"act_vs_calc_structure-{len(findings) + 1}",
                    "check": "act_vs_calc_structure",
                    "category": "Структура и реквизиты",
                    "title": f"Неверная единица измерения в акте/УПД по п. {num}",
                    "explanation": (
                        f"Позиция {num}: в акте/УПД указано «{act_row.get('unit')}», "
                        f"в Калькуляции — «{calc_row.get('unit')}»."
                    ),
                    "severity": "medium",
                    "confidence": 0.85,
                    "manual_review": True,
                    "sources": sources,
                }
            )

    return findings


def fin_vs_calc_order(entities, blocks):
    """Проверяет п. 5.3.2 Регламента: соответствие структуры и порядка финтаблицы Калькуляции."""
    findings = []
    calc_rows = entities.get("calc_rows") or []
    fin_rows = entities.get("fin_rows") or []
    if not calc_rows or not fin_rows:
        return findings

    block_index = _build_block_index(blocks)

    # 1. Вся калькуляция схлопнута в 1 строку финтаблицы
    if len(calc_rows) > 1 and len(fin_rows) == 1:
        fin_row = fin_rows[0]
        fin_src = _make_source(fin_row.get("src"), block_index, fin_row.get("unit", ""))
        calc_src = _make_source(
            calc_rows[0].get("src"), block_index, calc_rows[0].get("name", "")
        )
        sources = [s for s in (fin_src, calc_src) if s]
        findings.append(
            {
                "id": "fin_vs_calc_order-1",
                "check": "fin_vs_calc_order",
                "category": "Структура и реквизиты",
                "title": "Нарушение п. 5.3.2 Регламента: структура финтаблицы не соответствует Калькуляции",
                "explanation": (
                    f"В финансовой таблице представлена 1 сводная строка (ед. изм.: "
                    f"«{fin_row.get('unit') or '—'}») вместо {len(calc_rows)} пунктов Калькуляции."
                ),
                "severity": "high",
                "confidence": 0.9,
                "manual_review": False,
                "sources": sources,
            }
        )
        return findings

    # 2. Проверяем порядок пунктов, если номера совпадают с Калькуляцией
    calc_order = {
        str(r.get("num") or "").strip(): idx for idx, r in enumerate(calc_rows)
    }
    matched = []
    for fin_row in fin_rows:
        num = str(fin_row.get("num") or "").strip()
        if num in calc_order:
            matched.append((calc_order[num], num, fin_row))

    for i in range(1, len(matched)):
        prev_idx, prev_num, _ = matched[i - 1]
        curr_idx, curr_num, curr_row = matched[i]
        if curr_idx < prev_idx:
            fin_src = _make_source(curr_row.get("src"), block_index, f"п. {curr_num}")
            findings.append(
                {
                    "id": f"fin_vs_calc_order-{len(findings) + 1}",
                    "check": "fin_vs_calc_order",
                    "category": "Структура и реквизиты",
                    "title": "Нарушен порядок пунктов в финансовой таблице (п. 5.3.2 Регламента)",
                    "explanation": (
                        f"Пункт {curr_num} идёт после пункта {prev_num}, что нарушает "
                        f"последовательность пунктов в Калькуляции."
                    ),
                    "severity": "medium",
                    "confidence": 0.85,
                    "manual_review": True,
                    "sources": [fin_src] if fin_src else [],
                }
            )
            break

    return findings


def currency_rate_check(entities, blocks):
    """Проверяет наличие курса валют в финотчёте при наличии валютных платежей."""
    findings = []
    fin_blocks = [b for b in (blocks or []) if b.get("doc_type") == "fin_report"]
    if not fin_blocks:
        return findings

    currency_pat = re.compile(
        r"(иностранн\w*\s+валют|перевод\w*\s+иностранн|usd|eur|cny|юан|доллар|евро)",
        flags=re.IGNORECASE,
    )
    rate_pat = re.compile(
        r"(?:курс\w*|по\s+курсу|цб\s+рф)[^.\n]{0,40}\b\d{1,3}[.,]\d{2,4}\b",
        flags=re.IGNORECASE,
    )

    currency_block = None
    has_rate = False

    for block in fin_blocks:
        text = str(block.get("text") or "")
        if not text and block.get("rows"):
            text = " ".join(
                " ".join(str(c or "") for c in row) for row in block["rows"]
            )
        if not text:
            continue

        if currency_block is None and currency_pat.search(text):
            currency_block = block
        if rate_pat.search(text):
            has_rate = True

    if currency_block is not None and not has_rate:
        findings.append(
            {
                "id": "currency_rate-1",
                "check": "currency_rate",
                "category": "Расчёты",
                "title": "В финансовом отчёте не указан курс валют для пересчёта в рубли",
                "explanation": (
                    "В документах финансового отчёта обнаружен расчёт в иностранной валюте, "
                    "но не найдено указание курса валют (ЦБ РФ / курса пересчёта в рубли)."
                ),
                "severity": "medium",
                "confidence": 0.8,
                "manual_review": True,
                "sources": [
                    {
                        "src": currency_block["id"],
                        "doc": currency_block.get("doc", ""),
                        "page": currency_block.get("page", 1),
                        "quote": str(currency_block.get("text") or "")[:120],
                    }
                ],
            }
        )

    return findings


def photo_caption_dates(entities, blocks):
    """Проверяет даты в подписях к фото/рисункам содержательного отчёта."""
    findings = []
    period = entities.get("period") or {}
    p_from, p_to = period.get("from"), period.get("to")
    if not p_from or not p_to:
        return findings

    block_index = _build_block_index(blocks)
    caption_pat = re.compile(r"\b(рис\.|рисунок|фото)", flags=re.IGNORECASE)
    timestamp_pat = re.compile(r"\b\d{2}\.\d{2}\.\d{4}\s+\d{2}[.:]\d{2}\b")

    for item in entities.get("dates") or []:
        val = item.get("value") or ""
        if len(val) != 10:
            continue
        if p_from <= val <= p_to:
            continue

        block = block_index.get(item.get("src"))
        if not block or block.get("kind") != "text":
            continue
        block_text = str(block.get("text") or "")
        if not caption_pat.search(block_text) and not timestamp_pat.search(block_text):
            continue

        findings.append(
            {
                "id": f"photo_caption_dates-{len(findings) + 1}",
                "check": "photo_caption_dates",
                "category": "Даты и периоды",
                "title": "Дата в подписи к фото/рисунку вне отчётного периода",
                "explanation": (
                    f"На стр. {item.get('page')} в подписи к фото указана дата {item.get('raw')} "
                    f"({val}), выходящая за отчётный период ({p_from} — {p_to})."
                ),
                "severity": "high",
                "confidence": 0.9,
                "manual_review": False,
                "sources": [
                    {
                        "src": block["id"],
                        "doc": block.get("doc", ""),
                        "page": block.get("page", 1),
                        "quote": str(item.get("raw") or ""),
                    }
                ],
            }
        )

    return findings
