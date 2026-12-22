def winner(votes):
    scores = {}
    for code, points in votes:
        # 작품별 총점을 갱신하세요.
        pass
    # 총점이 가장 높은 작품 중 알파벳 순서가 앞선 것을 고르세요.
    return "?", 0


n = int(input())
votes = []
for _ in range(n):
    code, points = input().split()
    votes.append((code, int(points)))
print(*winner(votes))
