from pipeline.checks.arithmetic import (
    arith_row,
    arith_total,
    sum_cross_doc,
    sum_vs_primary,
)
from pipeline.checks.dates import period_invoice, period_primary, period_screens
from pipeline.checks.refs import ref_page, ref_requisites
from pipeline.checks.semantic import qty_consistency, tz_coverage
from pipeline.checks.structure import (
    act_vs_calc_structure,
    currency_rate_check,
    fin_vs_calc_order,
    photo_caption_dates,
)

# Реестр реализованных проверок
CHECKS = [
    arith_row,
    arith_total,
    sum_vs_primary,
    sum_cross_doc,
    period_primary,
    period_invoice,
    period_screens,
    ref_page,
    ref_requisites,
    # tz_coverage,
    qty_consistency,
    act_vs_calc_structure,
    fin_vs_calc_order,
    currency_rate_check,
    photo_caption_dates,
]
