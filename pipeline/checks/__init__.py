from pipeline.checks.arithmetic import (
    arith_row,
    arith_total,
    sum_vs_primary,
    sum_cross_doc
)

from pipeline.checks.dates import (
    period_primary,
    period_invoice,
    period_screens
)

from pipeline.checks.refs import (
    ref_page,
    ref_requisites
)

from pipeline.checks.semantic import tz_coverage, qty_consistency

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
]
