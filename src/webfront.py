"""
Основной файл роутингов Flask
"""
from pathlib import Path
from flask import Blueprint, request, render_template, flash, redirect, url_for, session, abort, jsonify
from src.storage import create_check_id, get_pdf_info, save_files, create_meta, load_meta, get_all_checks
from src.runner import start_pipeline, read_status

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


@webstart.route("/", methods=["GET"])
def start_page():
    return render_template("index.html", checks=get_all_checks())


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
    except FileNotFoundError:
        abort(404)
    return render_template("check.html", meta=meta, doc_names=DOC_NAMES)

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




