"""Single, deterministic reconstruction of the institution server. No checkout history."""
from hashlib import sha256

from scripts import python_trial_history as history

RELEASE = "R10.49.62"
BUNDLE = f"Autograde-Server-Source-{RELEASE}.bundle"
LIST = "inputs.sha256"
LIST_PIN = "aa959e782d7eb86b542f5657909c6b01b9169711940be6bf377f7b31a76440c7"
REFERENCE = dict(commit="298bee63dbabb56274c655640ac24627b0513f96",
                 tree="01d2faa189d29847181983059b521f1a142121b3",
                 sha256="7076222e6684016054e6ebf99447db977fcbe76f2b871df2cc5a5a25079e5508")
BRANCH = "refs/heads/main"
TAG = "refs/tags/" + RELEASE
git, require = history._git, history._require


def digest(data):
    return sha256(data).hexdigest()


def pinned(path, limit, expected):
    data, _ = history._read(history._physical(path), limit)
    require(digest(data) == expected, f"검증 기준과 다른 파일입니다 ({path.name}).")
    return data


def entries(listing):
    require(digest(listing) == LIST_PIN, "검토한 서버 소스 목록이 다릅니다.")
    items = {}
    for line in listing.decode("ascii").splitlines():
        pin, name = line.split("  ")
        history._validate_name(name)
        items[name] = pin
    require(len(items) == 457, "소스 파일 수를 확인하세요.")
    return items


def mode(name):
    return "100755" if name.endswith(".sh") else "100644"


def verify_tree(root, listing):
    # Git ignores files in web/.gitignore. Check the actual workspace as well.
    expected = entries(listing)
    observed = set()
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if rel.parts[0] == ".git":
            continue
        require(not path.is_symlink(), "소스 경로에 링크가 있습니다.")
        if not path.is_dir():
            name = rel.as_posix()
            require(name in expected, "목록에 없는 소스입니다.")
            pinned(path, 5 << 20, expected[name])
            observed.add(name)
    require(observed == set(expected) and not git(root, "remote") and not git(
        root, "status", "--porcelain", "--untracked-files=all"), "복원한 소스나 Git 상태가 다릅니다.")


def create(root, listing, work):
    """Do not run Git in the user's repository. Feed reviewed bytes to an empty repository."""
    repo = history._init(work, bare=True)
    stamp = history._identity(RELEASE)
    message = history._message(RELEASE)
    stream = bytearray(f"commit {BRANCH}\ncommitter {stamp}\ndata {len(message)}\n".encode() + message)
    stream.extend(b"\ndeleteall\n")
    for name, pin in entries(listing).items():
        data = pinned(root / name, 5 << 20, pin)
        stream.extend(f"M {mode(name)} inline {name}\ndata {len(data)}\n".encode())
        stream.extend(data)
        stream.extend(b"\n")
    git(repo, "fast-import", "--quiet", data=bytes(stream) + b"\ndone\n")
    git(repo, "update-ref", TAG, "HEAD")
    bundle = work / BUNDLE
    git(repo, "bundle", "create", "--version=2", str(bundle), BRANCH, TAG, "HEAD")
    return dict(commit=git(repo, "rev-parse", "HEAD").decode().strip(),
                tree=git(repo, "rev-parse", "HEAD^{tree}").decode().strip(),
                sha256=digest(history._read(bundle, 8 << 20)[0]))


def restore(bundle, listing, work, reference):
    """Only consume the verified private copy. A checkout never gets a remote."""
    raw = pinned(bundle, 8 << 20, reference["sha256"])
    copy = work / "verified.bundle"
    with copy.open("xb") as out:
        out.write(raw)
    root = history._init(work, bare=False)
    git(root, "bundle", "verify", str(copy))
    refs = git(root, "bundle", "unbundle", str(copy)).decode("ascii").splitlines()
    commit = reference["commit"]
    require(sorted(refs) == sorted(f"{commit} {ref}" for ref in (BRANCH, TAG, "HEAD")),
            "소스 판과 Git 참조를 확인하세요.")
    for ref in (BRANCH, TAG):
        git(root, "update-ref", ref, commit)
    require(git(root, "rev-parse", "HEAD^{tree}").decode().strip() == reference["tree"]
            and git(root, "rev-list", "--count", "--all") == b"1\n"
            and not git(root, "fsck", "--full", "--strict", "--no-reflogs", "--unreachable", "--no-progress"),
            "Git 원본 기록이 올바르지 않습니다.")
    observed = {}
    for row in git(root, "ls-tree", "-rz", "HEAD").rstrip(b"\0").split(b"\0"):
        fields, name = row.decode("ascii").split("\t")
        observed[name] = fields.rsplit(" ", 1)[0]
    require(observed == {n: mode(n) + " blob" for n in entries(listing)}, "Git 파일 형식이 올바르지 않습니다.")
    git(root, "read-tree", "HEAD")
    git(root, "checkout-index", "--all")
    verify_tree(root, listing)
    return root
