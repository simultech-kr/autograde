def rank_teams(teams):
    # 비교 기준을 차례대로 정하고, 정렬된 팀 번호 리스트를 반환하세요.
    return []


n = int(input())
teams = [tuple(map(int, input().split())) for _ in range(n)]
print(*rank_teams(teams))
