"""
Основной файл роутингов Flask
"""

import csv
from io import StringIO
import json
from pathlib import Path
from flask import Blueprint, request, render_template, flash, redirect, url_for, abort, jsonify, send_file, Response
from src.storage import create_check_id, save_files, create_meta, load_meta, get_all_checks
from src.runner import start_pipeline, read_status
from src.render_hl import draw_box

webstart = Blueprint("webstart", __name__)
DOC_TYPES = ["contract", "act", "invoice", "content_report", "fin_report"]
REPORT_TYPES = ["act", "invoice", "content_report", "fin_report"]
DOC_NAMES = {
    "contract": "Договор",
    "act": "Акт",
    "invoice": "Счет",
    "content_report": "Содержательный отчет",
    "fin_report": "Финансовый отчет"

}


# фукция загрузки нахождений. избегаем DRY

def load_findings(meta_dir):
    findings_path = meta_dir / 'findings.json'
    if not findings_path.exists():
        return None
    with open(findings_path, encoding="utf-8") as file:
        findings = json.load(file)

    # достаем bbox для каждого источника по id блока
    blocks_by_id = {}
    blocks_path = meta_dir / 'blocks.json'
    if blocks_path.exists():
        with open(blocks_path, encoding='utf-8') as file:
            blocks = json.load(file)
        for block in blocks:
            blocks_by_id[block["id"]] = block
    number = 0
    for finding in findings:
        number += 1
        if not finding.get("id"):
            finding["id"] = number

        for source in finding.get("sources", []):
            source["hl"] = None

            # если у источника есть своя рамка (например конкретная строка
            # таблицы), берём её. Иначе рамку всего блока по его id
            bbox = source.get("bbox")
            block = blocks_by_id.get(source.get("src"))
            if not bbox and block:
                bbox = block.get("bbox")

            # для скана целой страницы рамка на весь лист бесполезна,
            # лучше показать страницу без рамки
            is_full_scan = block is not None and block.get("kind") == "scan_ocr"

            if bbox and not is_full_scan:
                source["hl"] = str(str(bbox[0]) + "," + str(bbox[1]) + "," + str(bbox[2]) + "," + str(bbox[3]))

    return findings

# функция загрузки фидбека

def load_feedback(meta_dir):
    feedback_path = meta_dir / 'feedback.json'
    if not feedback_path.exists():
        return {}
    with open(feedback_path, encoding="utf-8") as file:
        return json.load(file)
@webstart.route("/", methods=["GET"])
def start_page():
    return render_template("index.html", checks=get_all_checks())


# читаем посчитанные метрики качества, если файл есть
def load_metrics():
    metrics_path = Path("eval/metrics.json")
    if not metrics_path.exists():
        return None
    try:
        with open(metrics_path, encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, OSError):
        return None


# страница с материалами проекта для преподавателя
@webstart.route("/docs", methods=["GET"])
def docs_page():
    return render_template(
        "docs.html",
        checks=get_all_checks(),
        metrics=load_metrics(),
    )


@webstart.route("/upload", methods=["POST"])
# функция загрузки файлов
def upload_page():
    files = []
    for doc_type in DOC_TYPES:
        for uploaded_file in request.files.getlist(doc_type):
            if uploaded_file.filename:
                files.append((doc_type, uploaded_file))
    has_contract = False
    has_report = False
    for doc_type, uploaded_file in files:
        if doc_type == "contract":
            has_contract = True
        if doc_type in REPORT_TYPES:
            has_report = True
    if not has_contract:
        flash("Загрузите договор")
        return redirect(url_for("webstart.start_page"))
    if not has_report:
        flash("Загрузите хотя бы один документ отчетности: акт, счет, содержательный или финансовый отчет")
        return redirect(url_for("webstart.start_page"))
    title = request.form.get("title", "").strip()
    check_id = create_check_id()
    try:
        files_info = save_files(check_id, files)
    except ValueError as error:
        flash(str(error), category="error")
        return redirect(url_for("webstart.start_page"))

    create_meta(check_id, title, files_info)
    return redirect(url_for("webstart.check_page", check_id=check_id))

# роут отображения загруженных файлов

@webstart.route("/check/<check_id>", methods=["GET"])
def check_page(check_id):
    try:
        meta = load_meta(check_id)
        target_path = url_for("webstart.report_page", check_id=check_id)
        report_available = (Path('data/uploads/'+check_id)/'findings.json').exists()
    except FileNotFoundError:
        abort(404)
    return render_template("check.html", meta=meta, doc_names=DOC_NAMES, report_available=report_available)

# роут запуска проверки
@webstart.route("/check/<check_id>/run", methods=["GET"])
def run_page(check_id):
    meta_dir = Path('data/uploads/' + check_id)
    start_pipeline(meta_dir)
    return render_template("success_run.html", check_id=check_id)

# роут проверки статуса

@webstart.route("/status/<check_id>", methods=["GET"])
def status_page(check_id):
    meta_dir = Path('data/uploads/' + check_id)
    return jsonify(read_status(meta_dir))

# роут отображения репорта

@webstart.route("/report/<check_id>", methods=["GET"])
def report_page(check_id):
    meta_dir = Path('data/uploads/' + check_id)
    # findings_path = meta_dir / 'findings.json'
    # проверка наличия файла
    findings = load_findings(meta_dir)


    if findings is None:
        return render_template("report.html", check_id=check_id,
                               findings = [],
                               shown_findings=[],
                               counts=None,
                               categories=[],
                               selected_category="",
                               selected_severity="",
                               only_manual=False)

    severity_order = {"high": 0, "medium": 1, "low": 2}

    def sort_key(finding):
        order = severity_order.get(finding.get("severity"), 3)
        confidence = finding.get("confidence") or 0
        return (order, -confidence)

    findings.sort(key=sort_key)
    # передача договора, периода и режима в сводке
    contract_number = None
    period_text = None
    entities_path = meta_dir / "entities.json"
    if entities_path.exists():
        with open(entities_path, encoding="utf-8") as file:
            entities = json.load(file)
        contract = entities.get("contract") or {}
        contract_number = contract.get("number")
        period = entities.get("period") or {}
        if period.get("from") and period.get("to"):
            period_text = period["from"] + " - " + period["to"]
    # фактический режим работы берём из mode.json, который пишет пайплайн.
    # Это надёжнее, чем угадывать по наличию обоснований LLM в замечаниях:
    # LLM могла отработать, но смысловых замечаний для комплекта не нашлось
    llm_mode = False
    mode_path = meta_dir / "mode.json"
    if mode_path.exists():
        with open(mode_path, encoding="utf-8") as file:
            mode_data = json.load(file)
        llm_mode = bool(mode_data.get("with_llm"))
    else:
        for finding in findings:
            if finding.get("llm_reason"):
                llm_mode = True

    feedback = load_feedback(meta_dir)
    counts = {
        "high": 0,
        "medium": 0,
        "low": 0,
        "manual": 0
    }

    for finding in findings:
        severity = finding.get("severity", "low")
        if severity in counts:
            counts[severity] += 1
        if finding.get("manual_review"):
            counts["manual"] += 1
    #
    # # достаем bbox для каждого источника по id блока
    # blocks_by_id = {}
    # blocks_path = meta_dir / 'blocks.json'
    # if blocks_path.exists():
    #     with open(blocks_path, encoding='utf-8') as file:
    #         blocks = json.load(file)
    #     for block in blocks:
    #         blocks_by_id[block["id"]] = block
    #
    # for finding in findings:
    #     for source in finding.get("sources", []):
    #         block = blocks_by_id.get(source.get("src"))
    #         source["hl"] = None
    #         if block and block.get("bbox"):
    #             bbox = block["bbox"]
    #             source["hl"] = str(str(bbox[0]) + "," + str(bbox[1]) + "," + str(bbox[2]) + "," + str(bbox[3]))

    categories = []
    for finding in findings:
        category = finding.get("category")
        if category and category not in categories:
            categories.append(category)
    select_category = request.args.get("category", "")
    select_severity = request.args.get("severity", "")
    only_manual = request.args.get("manual") == "1"

    number = 0
    for finding in findings:
        number += 1
        if not finding.get("id"):
            finding["id"] = number

    show_findings = []
    for finding in findings:
        if select_category and finding.get("category") != select_category:
            continue
        if select_severity and finding.get("severity") != select_severity:
            continue
        if only_manual and not finding.get("manual_review"):
            continue
        show_findings.append(finding)



    return render_template("report.html",
                           check_id=check_id,
                           findings=findings,
                           shown_findings=show_findings,
                           counts=counts,
                           categories=categories,
                           selected_category= select_category,
                           selected_severity= select_severity,
                           only_manual=only_manual,
                           feedback=feedback,
                           contract_number=contract_number,
                           period_text=period_text,
                           llm_mode=llm_mode
                           )


# роут рендеринга картинки с прямоугольником

@webstart.route('/page/<check_id>/<doc>/<int:page>', methods=["GET"])
def page_image(check_id, doc, page):
    doc_name = Path(doc).stem
    png_path = Path('data/uploads/' + check_id) / "pages" / ( doc_name + '_' + str(page) + '.png')
    if not png_path.exists():
        abort(404)
    hl = request.args.get("hl")
    image = draw_box(png_path, hl)
    return send_file(image, mimetype='image/png')



# роут скачивания файла findings.json

@webstart.route("/report/<check_id>/findings.json", methods=["GET"])
def export_json(check_id):
    findings_dir = Path('data/uploads/' + check_id) / "findings.json"
    if not findings_dir.exists():
        abort(404)
    return send_file(findings_dir, as_attachment=True, download_name="findings_" + str(check_id) + ".json")

# роут экспорта и сохранения в csv

@webstart.route("/report/<check_id>/findings.csv", methods=["GET"])
def export_csv(check_id):
    findings_dir = Path('data/uploads/' + check_id) / "findings.json"
    if not findings_dir.exists():
        abort(404)
    with open(findings_dir, encoding='utf-8') as file:
        findings = json.load(file)

    output = StringIO()
    writer = csv.writer(output, delimiter=';')
    writer.writerow(["№", "Проверка", "Категория", "Замечание", "Пояснение", "Важность",
                     "Уверенность", "Проверить вручную", "Документ", "Страница", "Цитата"])
    number = 0
    for finding in findings:
        number += 1

        docs = []
        pages = []
        quotes = []
        for source in finding.get("sources", []):
            docs.append(str(source.get("doc", "")))
            pages.append(str(source.get("page", "")))
            quotes.append(str(source.get("quote", "")))

        manual = "да" if finding.get("manual_review") else "нет"

        writer.writerow([
            finding.get("id", number),
            finding.get("check", ""),
            finding.get("category", ""),
            finding.get("title", ""),
            finding.get("explanation", ""),
            finding.get("severity", ""),
            finding.get("confidence", ""),
            manual,
            " | ".join(docs),
            " | ".join(pages),
            " | ".join(quotes),
        ])

    csv_bytes = output.getvalue().encode('utf-8-sig')
    return Response(csv_bytes, mimetype='text/csv',
                    headers={"Content-Disposition": "attachment; filename=findings_" + check_id + ".csv"},)

# роут сохранения ответа

@webstart.route("/report/<check_id>/finding/<finding_id>", methods=["GET"])
def finding_page(check_id, finding_id):
    meta_dir = Path('data/uploads/' + check_id)
    findings = load_findings(meta_dir)
    if findings is None:
        abort(404)

    # id замечания может быть строкой или числом, finding_id из URL всегда строка
    current = None
    for finding in findings:
        if str(finding["id"]) == str(finding_id):
            current = finding

    if current is None:
        abort(404)

    feedback = load_feedback(meta_dir)
    verdict = feedback.get(str(finding_id), None)
    return render_template("finding.html", check_id=check_id, finding=current, verdict=verdict)


# роут сохранения фидбека

@webstart.route("/report/<check_id>/finding/<finding_id>/feedback", methods=["POST"])
def save_feedback(check_id, finding_id):
    meta_dir = Path('data/uploads/' + check_id)
    feedback = load_feedback(meta_dir)

    feedback[str(finding_id)] = {
        "verdict": request.form.get("verdict", ""),
        "comment": request.form.get("comment", ""),
    }

    with open(meta_dir / "feedback.json", "w", encoding="utf-8") as file:
        json.dump(feedback, file, ensure_ascii=False, indent=2)

    return redirect(url_for("webstart.finding_page", check_id=check_id, finding_id=finding_id))


# роут открытия pdf файла

@webstart.route("/files/<check_id>/<doc>", methods=["GET"])
def open_file(check_id, doc):
    file_path = Path("data/uploads/" + check_id) / doc
    if not file_path.exists():
        print("Нет файла", file_path)
        abort(404)
    return send_file(file_path)