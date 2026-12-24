def rank_teams(teams):
    def order(team):
        number, solved, minutes = team
        return -solved, minutes, number

    return [team[0] for team in sorted(teams, key=order)]


n = int(input())
teams = [tuple(map(int, input().split())) for _ in range(n)]
print(*rank_teams(teams))
