def edit(commands):
    clips = []
    for command in commands:
        if command[0] == "ADD":
            clips.append(command[1])
        elif clips:
            clips.pop()
        else:
            break
    return " ".join(clips) if clips else "EMPTY"


n = int(input())
commands = [input().split() for _ in range(n)]
print(edit(commands))
