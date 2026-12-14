import re

months_ru = {
    "январ": "01",
    "феврал": "02",
    "март": "03",
    "апрел": "04",
    "ма": "05",
    "июн": "06",
    "июл": "07",
    "август": "08",
    "сентябр": "09",
    "октябр": "10",
    "ноябр": "11",
    "декабр": "12",
}


# функция чистит текст от лишних пробелов
# "  Счет   на\nоплату\xa0\xa0№ 10  " -> "Счет на оплату № 10"
def clean_spaces(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_number(raw):
    # если передали пустую строку -> выходим
    if not raw:
        return None
    s = str(raw).replace("\xa0", " ").strip()
    # если
    if s in {"-", "—", "–", ""}:
        return None
    # убираем валюту, лишние пробелы
    # оставляем цифры, пробелы, точку, запятую, минус
    # "612 816,94 руб." -> "612816.94"
    s = re.sub(r"[^\d,.\-\s]", "", s).strip(" .,-")
    s = re.sub(r"\s+", "", s)
    if not s:
        return None

    # если есть и точка, и запятая - смотрим, что стоит правее как десятичный разделитель
    # "1.250.000,50" -> "1250000.5" (float)
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")

    # формат платежных поручений с дефисом перед копейками: 11796158-67 -> 11796158.67
    s = re.sub(r"-(\d{2})$", r".\1", s)

    # проверяем, что вся строка целиком соответствует формату десятичного числа
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        return None

    return round(float(s), 2)


# функция принимает название месяца в любом падеже и возращает его номер
# "  ОКТЯБРЬ\n" -> "10"
def month_to_num(month):
    low_month = month.lower().strip()
    for stem, num in months_ru.items():
        if low_month.startswith(stem):
            return num
    return None


# функция ищет дату в тексте и приводит ее к ISO
def parse_iso_date(raw):
    s = clean_spaces(raw)
    # обработка дат формата DD.MM.YYYY и DD.MM.YY
    # 03.07.25 -> "2025-07-03"
    m = re.search(r"\b(\d{2})\.(\d{2})\.(\d{2,4})\b", s)
    if m:
        day, month, year = m.groups()
        if len(year) == 2:
            year = f"20{year}"
        return f"{year}-{month}-{day}"
    # обработка дат формата "«30» ноября 2025 г."
    # «7» ноября 2024 г. -> "2024-11-07"
    m = re.search(r"[«\"']?(\d{1,2})[»\"']?\s+([А-Яа-яЁё]+)\s+(\d{4})", s)
    if m:
        day, month_word, year = m.groups()
        month_num = month_to_num(month_word)
        if month_num:
            return f"{year}-{month_num}-{int(day):02d}"

    # обработка дат формата "ноябрь 2025 г."
    # "ноябрь 2025 г." -> "2025-11"
    m = re.search(r"\b([А-Яа-яЁё]+)\s+(\d{4})\b", s)
    if m:
        month_word, year = m.groups()
        month_num = month_to_num(month_word)
        if month_num:
            return f"{year}-{month_num}"

    return None


# функция находит в текстовом блоке все упоминания дат и месяцев, приводит к ISO, возаращает список словарей с привязкой к странице и id блока
# "text = "Даты отправки: 15.12.2025, 18.12.2025 и 23.12.2025" page = 4, src = "content_report:4:s0""
# -> Список из 3 словарей со значениями "2025-12-15", "2025-12-18", "2025-12-23" и одинаковыми src и page
def extract_all_dates(text, page, src):
    results = []
    seen = set()
    patterns = [
        r"\b\d{2}\.\d{2}\.\d{2,4}\b",
        r"[«\"']?\d{1,2}[»\"']?\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\s+\d{4}",
        r"\b(?:январ[ьяе]|феврал[ьяе]|март[ае]?|апрел[ьяе]|ма[йяе]|июн[ьяе]|июл[ьяе]|август[ае]?|сентябр[ьяе]|октябр[ьяе]|ноябр[ьяе]|декабр[ьяе])\s+\d{4}\b",
    ]
    for pat in patterns:
        for match in re.finditer(pat, text, flags=re.IGNORECASE):
            raw_val = clean_spaces(match.group(0))
            iso_val = parse_iso_date(raw_val)
            if iso_val and (iso_val, raw_val) not in seen:
                seen.add((iso_val, raw_val))
                results.append(
                    {
                        "value": iso_val,
                        "raw": raw_val,
                        "page": page,
                        "src": src,
                    }
                )
    return results


# функция находит в тексте временной интервал и возвращает кортеж из двух дат
# "Отчетный период оказания услуг: с 01.11.2025 по 30.11.2025" -> ("2025-11-01", "2025-11-30")
def extract_period_range(text):
    m = re.search(
        r"с\s+([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{2,4}|\s+[А-Яа-яЁё]+\s+\d{4}))\s*г?\.?\s+по\s+([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{2,4}|\s+[А-Яа-яЁё]+\s+\d{4}))",
        text,
        flags=re.IGNORECASE,
    )
    if m:
        return parse_iso_date(m.group(1)), parse_iso_date(m.group(2))
    return None, None


# функция проходит по всем текстовым блокам комплекта документов и собирает карточку договора: номер, дата, название подрядчика, инн, id блока
def extract_contract_header(blocks):
    info: dict[str, str | None] = {
        "number": None,
        "date": None,
        "contractor": None,
        "inn": None,
        "src": None,
    }
    # игнорируем таблицы и скриншоты и читаем только текстовые абзацы
    for b in blocks:
        if b.get("kind") != "text":
            continue
        text = b.get("text", "")
        doc_type = b.get("doc_type")
        # поиск номер и даты договора
        # обрабатывает "Договора от 11.07.2025 г. № К25-174" и "Договора № К24-145 от «22» мая 2024 г."
        if not info["number"] or not info["date"]:
            m = re.search(
                r"Договор[ауе]?\s+(?:от\s+([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{4}|\s+[А-Яа-яЁё]+\s+\d{4}))\s*г?\.?\s*№\s*([А-ЯA-Z0-9\-/]+)|№\s*([А-ЯA-Z0-9\-/]+)\s+от\s+([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{4}|\s+[А-Яа-яЁё]+\s+\d{4})))",
                text,
                flags=re.IGNORECASE,
            )
            if m:
                if m.group(1) and m.group(2):
                    info["date"] = parse_iso_date(m.group(1))
                    info["number"] = m.group(2).strip()
                elif m.group(3) and m.group(4):
                    info["number"] = m.group(3).strip()
                    info["date"] = parse_iso_date(m.group(4))
                info["src"] = b["id"]
        # ищем наименование исполнителя, отсеиваем заказчика (АНО "МЭЦ")
        if not info["contractor"] and doc_type in {"contract", "act", "invoice"}:
            m_exec = re.search(
                r"(?:общество с ограниченной ответственностью|ООО|ИП)\s+[«\"]([А-Яа-яA-Za-z0-9\-\s]+)[»\"]",
                text,
                flags=re.IGNORECASE,
            )
            if m_exec and "московский экспортный центр" not in m_exec.group(0).lower():
                info["contractor"] = clean_spaces(m_exec.group(0))
                if not info["src"]:
                    info["src"] = b["id"]
        # ищем инн исполнителя (отсеиваем инн заказчика)
        if not info["inn"] and doc_type in {"contract", "act", "invoice"}:
            for inn_m in re.finditer(r"ИНН\s*:?\s*(\d{10,12})", text):
                inn_val = inn_m.group(1)
                if inn_val != "7710012211":
                    info["inn"] = inn_val
                    break
    return info


# функция сканирует блоки на оплату и вытаскивает из них ключевые реквизиты и суммы
def extract_invoice_info(blocks):
    inv: dict[str, str | float | None] = {
        "number": None,
        "date": None,
        "base_contract": None,
        "period_text": None,
        "sum": None,
        "vat": None,
        "src": None,
    }
    for b in blocks:
        if b.get("doc_type") != "invoice":
            continue
        text = b.get("text", "")
        # поиск номера и даты счета
        # "Счет на оплату № УТ-4620 от 10.11.2025" -> "number": "УТ-4620", "date": "2025-11-10", "src": "invoice:1:b2"
        m_num = re.search(
            r"Счет(?:-фактура)?\s+на\s+оплату\s*№\s*([А-ЯA-Z0-9\-/]+)\s+от\s+([«\"']?\d{1,2}[»\"']?(?:\.\d{2}\.\d{4}|\s+[А-Яа-яЁё]+\s+\d{4}))",
            text,
            flags=re.IGNORECASE,
        )
        if m_num:
            inv["number"] = m_num.group(1).strip()
            inv["date"] = parse_iso_date(m_num.group(2))
            inv["src"] = b["id"]

        # поиск основания платежа
        m_base = re.search(r"Основание\s*:?\s*(.+)", text, flags=re.IGNORECASE)
        if m_base and not inv["base_contract"]:
            inv["base_contract"] = clean_spaces(m_base.group(1))

        # поиск отчетного периода в скобках
        m_per = re.search(
            r"\((за\s+(?:январь|февраль|март|апрель|май|июнь|июль|август|сентябрь|октябрь|ноябрь|декабрь)(?:\s+\d{4})?)\)",
            text,
            flags=re.IGNORECASE,
        )
        if m_per:
            inv["period_text"] = clean_spaces(m_per.group(1))

        # поиск итоговой суммы и ндс
        m_total = re.search(
            r"(?:Всего\s+к\s+оплате|Итого)\s*:?\s*([\d\s]+[.,]\d{2})",
            text,
            flags=re.IGNORECASE,
        )
        if m_total:
            inv["sum"] = parse_number(m_total.group(1))

        m_vat = re.search(
            r"НДС\s*\d*%?\s*:?\s*([\d\s]+[.,]\d{2})", text, flags=re.IGNORECASE
        )
        if m_vat:
            inv["vat"] = parse_number(m_vat.group(1))

    return inv


# функция извлекает нумерованные заголовки вида '3.5.1 Название пункта', отсеивая даты
def extract_numbered_headings(text: str) -> list[dict]:
    results = []
    for line in text.splitlines():
        line = clean_spaces(line)
        m = re.match(r"^(\d+(?:\.\d+)+)\.?\s+(.+)$", line)
        if not m:
            continue
        num, title = m.group(1), m.group(2).strip()
        # отсеиваем даты вида 10.11.2025 или 10.11.25
        if re.fullmatch(r"\d{2}\.\d{2}\.\d{2,4}", num):
            continue
        results.append({"num": num, "title": title})
    return results


# функция находит в тексте количество отправленных или подготовленных рассылок
# "В отчётном периоде проведено 11 рассылок для клиентов" -> [{"count": 11, "raw": "11 рассылок"}]
def extract_counts_mentions(text):
    items = []
    for m in re.finditer(
        r"\b(\d+)\s+(?:уникальных\s+)?(?:email[\-\s]?)?рассыл(?:ок|ки|ку)\b",
        text,
        flags=re.IGNORECASE,
    ):
        items.append({"count": int(m.group(1)), "raw": clean_spaces(m.group(0))})

    return items
