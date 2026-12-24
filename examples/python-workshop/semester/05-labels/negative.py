def normalize(label):
    parts = label.replace("-", " ").strip().split(" ")
    return "-".join(parts).upper()


print(normalize(input()))
