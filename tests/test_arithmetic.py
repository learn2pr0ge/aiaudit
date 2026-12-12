from pipeline.checks.arithmetic import arith_row

entities = {
    "calc_rows": [
        {
            "num": "1",
            "name": "Разработка писем",
            "qty": 12,
            "price": 2000,
            "sum": 24000
        },
        {
            "num": "2",
            "name": "Анализ продуктов",
            "qty": 5,
            "price": 2000,
            "sum": 15000
        }
    ]
}

blocks = []

arith_row(entities, blocks)