"""Inspect pinned offline ZIPs as data. Never unpack or import supplied program files."""
from base64 import b64encode
from collections import defaultdict
from email.parser import BytesHeaderParser
from hashlib import sha512
from io import BytesIO
import json
import re
from tarfile import open as open_tar
from zipfile import ZipFile

from scripts.build_cohort_receiving import _read
from scripts.build_compact_portal import select_release
from scripts.institution_packages import digest, require
from scripts.portal_intake import catalog, intake, notices


BOARD = "Autograde-Portal-Evidence-R10.49.50"
PIN = "3fd50eddb52a9c3e0a973ad2c24e41b660eeae33beb9e49b134e5eb74a1c59ea"
ORIGINAL = "f05d257f380dda78798ad876fa18cec21ec5c708636c8cdf51c65b813f1a38c3"
VENDOR = "component-0198"
SERVER = "component-0261"
LAB = "source/release/Autograde-Python-Lab.zip"
LAB_PIN = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
SEMVER = "package/dist/compiled/semver/index.js"


def pinned(path, pin, limit):
    data = _read(path, limit)
    require(digest(data) == pin, f"{path.name} 파일의 지문이 다릅니다.")
    return ZipFile(BytesIO(data))


def original(media, name, pins, number=52):
    return pinned(catalog.source(media, name, release=number), pins[name], 160 << 20)


def wheel(raw):
    with ZipFile(BytesIO(raw)) as z:
        path, = [name for name in z.namelist() if name.endswith(".dist-info/METADATA")]
        data = z.read(path)
    headers = BytesHeaderParser().parsebytes(data)
    name = re.sub(r"[-_.]+", "-", headers["Name"]).lower()
    return name, headers["Version"], data


def members(raw, wanted, *, npm=False):
    result = {}
    with open_tar(mode="r|gz", fileobj=BytesIO(raw)) as tar:
        for entry in tar:
            # DefinitelyTyped archives may start with e.g. "node v24.19/".
            key = entry.name
            if npm and re.fullmatch(r"[^/]+/package\.json", key):
                key = "package/package.json"
            if key in wanted:
                require(entry.isfile() and key not in result, "중복되거나 잘못된 내부 파일입니다.")
                result[key] = tar.extractfile(entry).read()
    require(result.keys() == wanted, "필요한 내부 근거 파일이 없습니다.")
    return result


def _dependencies(media, number, pins, ed, target):
    """Read only from the same bytes checked against this release's independent pins."""
    name = catalog.install(ed, target, number)
    with original(media, name, pins, number) as outer:
        with ZipFile(BytesIO(outer.read(f"Autograde-Compact-{ed}-{target}.zip"))) as inner:
            manifest = json.loads(inner.read("manifest.json"))
            data = inner.read("packages.zip")
            require((manifest["release"], manifest["edition"], manifest["target"]) ==
                    (catalog.version(number), ed, target) and
                    manifest["files"]["packages.zip"] == {"sha256": digest(data), "size": len(data)}
                    and digest(inner.read("server.tar.gz")) == select_release(number).ARCHIVES[ed],
                    "설치본의 종류, 서버 또는 의존성 지문이 다릅니다.")
    return data, manifest["packages"]


def _server_inputs(media, number, pins):
    prefix = "Autograde-Institution-Python/source/"
    paths = {"pyproject.toml", "uv.lock", "release/server-requirements.txt", LAB.removeprefix("source/"),
             "web/package-lock.json", "web/package.json", "scripts/deploy/web_vendor/semver/index.js",
             "scripts/deploy/web_vendor/semver/package.json"}
    with original(media, catalog.update(number), pins, number) as update:
        for ed in intake.EDITIONS:
            program = update.read(f"server/{ed}.tar.gz")
            require(digest(program) == select_release(number).ARCHIVES[ed], "갱신본의 서버 지문이 다릅니다.")
            yield ed, members(program, {prefix + p for p in paths})


def compare_dependencies(media, number):
    """Compare the delivered archives themselves. No signature or approval is carried over."""
    previous = number - 1
    require(previous in catalog.RELEASES, "대조할 이전 판의 검토 자료가 없습니다.")
    before, after = catalog.expected(previous), catalog.expected(number)
    profiles, packages = {}, set()
    for ed in intake.EDITIONS:
        for target in intake.TARGETS:
            old, rows = _dependencies(media, previous, before, ed, target)
            current, actual = _dependencies(media, number, after, ed, target)
            key = f"{ed}/{target}"
            require(old == current and rows == actual, f"{key} 의존성 파일 또는 명세가 변경됐습니다.")
            with ZipFile(BytesIO(current)) as z:
                require(len(z.namelist()) == len(actual) and set(z.namelist()) == {r["member"] for r in actual},
                        "의존성 목록에 누락이나 중복이 있습니다.")
                for row in actual:
                    pin = digest(z.read(row["member"]))
                    require(pin == row["sha256"], "의존성 원본과 명세의 지문이 다릅니다.")
                    packages.add(pin)
            profiles[key] = dict(packages=len(actual), sha256=digest(current), size=len(current))
            del old, current
    former = dict(_server_inputs(media, previous, before))
    latest = dict(_server_inputs(media, number, after))
    require(former == latest, "서버의 잠금 파일, 실습 도구 또는 교체 코드가 변경됐습니다.")
    return dict(release=catalog.version(number), previous=catalog.version(previous),
                packages_byte_identical=True, unique_packages=len(packages), profiles=profiles,
                server_inputs_byte_identical=True,
                server_inputs={ed: {p: digest(raw) for p, raw in files.items()} for ed, files in latest.items()},
                server_wheel_changed=select_release(previous).WHEEL != select_release(number).WHEEL,
                **notices.FLAGS)


class Evidence:
    def __init__(self, media, number=52):
        self.number = number
        self.release = select_release(number)
        require(self.release.VERSION == catalog.version(release=number), "설치본과 증빙 목록의 판이 다릅니다.")
        path = media / (BOARD + "-corrected") / (BOARD + ".zip")
        with pinned(path, PIN, 8 << 20) as z:
            self.texts = {p: z.read(p) for p in z.namelist() if p.startswith(("notices/", "reference/"))}
            inventory = json.loads(z.read("inventory.json"))["components"]
            self.cases = {r["id"]: r for r in json.loads(z.read("review.json"))["rows"]}
            self.packages = {r["sha256"]: r for r in json.loads(z.read("packages.json"))["packages"]}
        self.inventory = {r["reference_id"]: r for r in inventory}
        self.known = {r["evidence"]: r for r in inventory if r["group"] in ("npm", "python")}
        self.browser = [r for r in inventory if r["group"] == "browser"]
        self.nested = defaultdict(dict)
        for row in inventory:
            if row["group"] == "npm-nested" and row["reference_id"] != VENDOR:
                parent, suffix = row["note"].split(" · ")[1].split("/", 1)
                self.nested[parent]["package/" + suffix] = row
        require(len(self.browser) == 13 and {k: len(v) for k, v in self.nested.items()} ==
                {"next": 146, "undici": 2}, "고정한 이전 목록과 구성이 다릅니다.")
        self.cache = {}
        self.server_files = {}

    def inspect_server(self, raw, ed):
        require(digest(raw) == self.release.ARCHIVES[ed], "설치본과 갱신본의 서버가 다릅니다.")
        if ed not in self.server_files:
            prefix = "Autograde-Institution-Python/"
            vendor = self.inventory[VENDOR]["origin"]
            app = self.inventory[SERVER]["origin"]
            selection = {LAB, app, vendor, "source/web/package-lock.json"}
            found = members(raw, {prefix + path for path in selection})
            files = {p: found[prefix + p] for p in selection}
            require(digest(files[LAB]) == LAB_PIN and digest(files[app]) == self.release.WHEEL
                    and digest(files[vendor]) == self.inventory[VENDOR]["evidence"],
                    "서버와 실습 도구의 구성 지문이 다릅니다.")
            name, version, data = wheel(files[app])
            require((name, version) == ("school-autograde", "0.1.0"), "서버 wheel 버전을 확인하세요.")
            self.server_files[ed] = dict(metadata=data, lock=json.loads(files["source/web/package-lock.json"])["packages"])
        return self.server_files[ed]

    def inspect_package(self, row, raw, key, lock):
        sha = digest(raw)
        require(sha == row["sha256"] and len(raw) == row["size"], "패키지 지문 또는 크기가 다릅니다.")
        ref = self.packages[sha]
        require(key in ref["targets"] and all(ref[k] == row[k] for k in ("name", "version", "member", "kind", "role")),
                "기종과 패키지 정보가 일치하지 않습니다.")
        if row["kind"] == "npm":
            actual = sha512(raw)
            entry = lock[ref["lock_path"]]
            require(actual.hexdigest() == row["sha512"] and entry["version"] == row["version"]
                    and entry["integrity"] == "sha512-" + b64encode(actual.digest()).decode(),
                    "npm 잠금 파일과 배포 파일이 다릅니다.")
        if sha not in self.cache:
            nested = {}
            if row["kind"] == "wheel":
                name, version, _ = wheel(raw)
            else:
                children = self.nested.get(row["name"], {})
                wanted = {"package/package.json", *children}
                if row["name"] == "next":
                    wanted.add(SEMVER)
                data = members(raw, wanted, npm=True)
                pkg = json.loads(data["package/package.json"])
                name, version = pkg["name"], pkg["version"]
                for path, historical in children.items():
                    require(digest(data[path]) == historical["evidence"], "내장 파일의 근거 지문이 다릅니다.")
                    ver = json.loads(data[path]).get("version") if path.endswith("/package.json") else None
                    require(not ver or ver == historical["version"], "내장 코드와 참고 버전이 다릅니다.")
                    nested[path] = (historical, ver)
                if SEMVER in data:
                    nested[SEMVER] = (None, digest(data[SEMVER]))
            require((name, version) == (row["name"], row["version"]), f"{name} 패키지 명세가 다릅니다.")
            self.cache[sha] = nested
        return self.cache[sha]

    def match(self, case):
        old = self.cases[case["id"]]
        require(all(case[k] == old[k] for k in ("title", "topic", "group", "version", "remaining"))
                and all(case["prior_board"][k] == old[k] for k in ("notices", "sources", "related")),
                "이전 근거와 검토 항목이 다릅니다.")
        if case["id"] == SERVER:
            require(case["sha256"] == self.release.WHEEL and case["previous_sha256"] == old["sha256"],
                    "기존 서버와 현재 서버 지문을 구별하세요.")
        else:
            require(case["sha256"] == old["sha256"], "기존 검토 항목의 지문이 다릅니다.")
        return old
