def arith_row (entities, blocks):
    findings = []
    
    for row in entities.get("calc_rows", []):
        quantity = row.get("qty")
        price = row.get("price")
        actual_sum = row.get("sum")
        
        # Без всех трёх значений проверить расчёт невозможно
        if quantity is None or price is None or actual_sum is None:
            continue
        
        
        expected_sum = quantity * price
        defference = abs(expected_sum - actual_sum)
        
        if defference > 1: 
            print("Обнаружена ошибка:", row.get("name"))
            
    return findings