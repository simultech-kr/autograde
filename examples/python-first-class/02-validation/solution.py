def read_quantity(text):
    try:
        value = int(text)
    except ValueError:
        return None
    if 1 <= value <= 9:
        return value
    return None


total = 0
invalid = 0
for token in input().split():
    quantity = read_quantity(token)
    if quantity is None:
        invalid += 1
    else:
        total += quantity
print(total, invalid)
