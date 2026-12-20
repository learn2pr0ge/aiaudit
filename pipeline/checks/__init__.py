from pipeline.checks.arithmetic import (
    arith_row,
    arith_total,
    sum_vs_primary,
    sum_cross_doc,
    sum_vs_calc_note,
    note_vs_invoice
)

from pipeline.checks.dates import (
    period_primary,
    period_invoice,
    period_screens,
    bad_datetime
)

from pipeline.checks.refs import (
    ref_page,
    ref_requisites,
    same_id_in_doc
)

from pipeline.checks.regulation import (
    act_header, not_in_price, report_photos, title_page, structure_report,
    structure_calc, currency_rate
)

# Проверки на правилах. Не требуют LLM и эмбеддингов, работают быстро
RULE_CHECKS = [
    arith_row,
    arith_total,
    sum_vs_primary,
    sum_cross_doc,
    sum_vs_calc_note,
    note_vs_invoice,
    period_primary,
    period_invoice,
    period_screens,
    bad_datetime,
    ref_page,
    ref_requisites,
    same_id_in_doc,
    act_header,
    not_in_price,
    report_photos,
    title_page,
    structure_report,
    structure_calc,
    currency_rate,
]


# Проверки через LLM и эмбеддинги грузят тяжёлую модель bge-m3,
# поэтому их модуль импортируем лениво — только когда они реально нужны.
# Так прогон без LLM не тратит время на загрузку модели
def get_llm_checks():
    from pipeline.checks.semantic import (
        tz_coverage, qty_consistency, calc_match, timesheet_vision
    )
    return [tz_coverage, qty_consistency, calc_match, timesheet_vision]


# Полный список проверок: правила плюс проверки через LLM
def get_all_checks():
    return RULE_CHECKS + get_llm_checks()


# Имена проверок через LLM — чтобы eval знал, какие строки эталона
# относятся к LLM-режиму, не импортируя тяжёлый модуль
LLM_CHECK_NAMES = ["tz_coverage", "qty_consistency", "calc_match"]
