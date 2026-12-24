def winner(votes):
    scores = {}
    for code, points in votes:
        scores[code] = scores.get(code, 0) + points
    best_code = ""
    best_score = 0
    for code in sorted(scores):
        if scores[code] > best_score:
            best_code = code
            best_score = scores[code]
    return best_code, best_score


n = int(input())
votes = []
for _ in range(n):
    code, points = input().split()
    votes.append((code, int(points)))
print(*winner(votes))
