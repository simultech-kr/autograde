def normalize(label):
    parts = label.replace("-", " ").split()
    return "-".join(parts).upper()


print(normalize(input()))
