"""Trace ten Mac IDE notice candidates to their shipped files.

The caller authenticates both archives. The mappings below also pin the specific
local bytes that support each observation. Never follow a path supplied by a
report or infer licensing approval from a parent package's declaration.
"""
from __future__ import annotations

from hashlib import sha256
import json
from typing import NamedTuple


class _Package(NamedTuple):
    root: str
    name: str
    version: str
    manifest_sha256: str


class _Candidate(NamedTuple):
    parent: _Package
    file: str
    digest: str
    markers: tuple[tuple[str, str], ...]
    finding: str
    action: str
    category: str = "하위 고지"

    @property
    def location(self):
        return self.parent.root + self.file

    @property
    def original(self):
        return f"notices/ides/text/{self.digest}.txt"


_APP = "Contents/Resources/editor/app/"
_MERMAID = _APP + "extensions/mermaid-markdown-features/node_modules/"
_NODE = _APP + "node_modules/"
_TAILWIND = _Package(_MERMAID + "tailwindcss/", "tailwindcss", "3.4.19",
                     "969a9400c6b59a0c5b3dd8ac7d083613fedf78a258cef37938c36cf452ca9349")
_TINYEXEC = _Package(_MERMAID + "tinyexec/", "tinyexec", "1.0.4",
                     "f8d9c1ded3cccc4b1269e22344dacbeb641556a8a1ce3f722a0741c1c5a98b0d")
_ICONS = _Package(_APP + "extensions/theme-modern-icons/", "vscode-modern-icons", "1.0.0",
                  "4516d630b151562ed26919a002e21b2a5e63bd99f309cd1cdb7b38e5de6b0939")
_SPDLOG = _Package(_NODE + "@vscode/spdlog/", "@vscode/spdlog", "0.15.8",
                   "9c5182a41fe9287f92469e6de69d3633f061895b8591e6f7dffe273749c1a23a")
_SQLITE = _Package(_NODE + "@vscode/sqlite3/", "@vscode/sqlite3", "5.1.12-vscode",
                   "5242b530769028cafcec857815ef783a4b310ce157572231730498057895a008")
_CPU = _Package(_NODE + "cpu-features/", "cpu-features", "0.0.10",
                "c47e0020f5434c5b87b7a108c07fd7042656c2524ca2387c4b132adde52fa985")
_UNDICI = _Package(_NODE + "undici/", "undici", "7.29.1",
                   "10e55f4adb6a43e72823ea235ff6a0c777db1ef68e3a1c810f0246e1b9332d8b")
_TEA = "build/Release/obj/gen/sqlite-autoconf-3390400/tea/"
_SPD = "deps/spdlog/include/spdlog/"

# Paths are retained separately even when the review stores a single identical
# text. Each additional marker is relative to that exact installed package.
_CANDIDATES = (
    *(_Candidate(
        _TAILWIND, f"{part}/css/LICENSE",
        "c15f7afc9058d8a9995c2922a4c5812ac16a17647b2eb84014bb2fccada131c9",
        ((f"{part}/css/preflight.css", "1d85e5cc0262f68a4f1313c4754a61c7ff56da4cc24866e76bcde9d4e467feac"),),
        "Preflight CSS에 함께 실린 MIT 고지입니다. lib와 src의 CSS와 고지문이 각각 일치합니다.",
        "두 경로를 같은 원문에 연결하고 CSS 고지의 저작권자 다섯 명을 확인하세요.",
    ) for part in ("lib", "src")),
    *(_Candidate(
        _TAILWIND, f"{part}/value-parser/LICENSE",
        "3687447039151857a6ba378db062172c7f33d4aa70a615c87a43a9c50e990485",
        ((f"{part}/value-parser/README.md", "f44cb2e9aca93ac7226d950f5a20a2507ed5f9287ee8ac3eafd51b8ec21006ea"),),
        "README가 postcss-value-parser를 수정해 포함했다고 밝힙니다. lib와 src의 고지문이 같습니다.",
        "수정된 파서에 Bogdan Chadkin의 고지를 연결하고 원본 버전과 변경 내역을 확인하세요.",
    ) for part in ("lib", "src")),
    _Candidate(
        _TINYEXEC, "dist/LICENSES.txt",
        "538cf6250ba4f1ecf9986515e6db7885fd8f28892ab593f4f3dfb78a5deb6159",
        (("dist/main.mjs", "79e4d1aacfa676f4807a8dee52fa21db43ff0abd278d8996ee0138bfd579aee1"),),
        "main.mjs에 합쳐진 여섯 패키지의 고지입니다. ISC는 isexe 2.0.0과 which 2.0.2, "
        "MIT는 path-key 3.1.1, cross-spawn 7.0.6, shebang-regex 3.0.0, shebang-command 2.0.0입니다.",
        "여섯 패키지의 버전을 구성 목록에 대조하고 LICENSES.txt의 각 고지를 함께 보관하세요.",
    ),
    _Candidate(
        _ICONS, "fileicons/images/license.svg",
        "092d038ae88da69785339ed0d979150c6f84c1dea4aeb834e6ac04d987ea6fd5",
        (("fileicons/vscode-modern-icons-icon-theme.json",
          "30969d4512cb96ba60993fac3e84b9967effe51a81b0a2cd6af7c1ca89bffdd3"),),
        "테마 설정에서 LICENSE 파일을 표시할 때 사용하는 16×16 SVG 아이콘입니다.",
        "고지문 집계에서만 제외하고 아이콘 원본의 출처와 테마의 적용 조건을 확인하세요.",
        category="아이콘",
    ),
    _Candidate(
        _SPDLOG, "deps/spdlog/LICENSE",
        "a7241a379cb98d37788f82c2fc2e484c3ae85dae881fd3406f0637644850926f",
        ((_SPD + "version.h", "11ea5b570c7e7a0a1f213c50bf6df96342acbe67346469ad1b1197f3d19c98a4"),
         (_SPD + "fmt/bundled/core.h", "9499dc187c78f4f88c55f878afd375662912439b0cff69c8299a6054350432f7"),
         (_SPD + "fmt/bundled/format.h", "bf68a9fb87c98e49258cccf6ca3d6e7c9cc1ee358e642cc535ee80579623b724")),
        "spdlog 1.12.0의 MIT 고지가 fmt를 별도로 언급합니다. 동봉된 fmt 헤더의 버전은 9.1.0입니다.",
        "spdlog 고지와 fmt의 format.h에 있는 고지·예외 문구를 분리해 배포 형태별로 검토하세요.",
    ),
    _Candidate(
        _SQLITE, _TEA + "license.terms",
        "66e056b6e8687f32af30d5187611b98b12a8f46f07aaf62f43585f276e8f0ac9",
        ((_TEA + "README", "cb94b23c8d1c99464dd2c2d80d3b6f02b371b95e8ae10f8dbf918142e94ad413"),
         (_TEA + "configure.ac", "e8bea7c288f73545a7277c2f2b4beaf3cfaaf7c3c0680688757e283930823d72")),
        "빌드 폴더의 SQLite 3.39.4 Tcl 확장(TEA)에 저작권 포기 문구가 있습니다.",
        "Tcl 확장의 배포 필요성을 확인하고 포함한다면 해당 문구의 적용 범위를 별도로 검토하세요.",
    ),
    _Candidate(
        _CPU, "deps/cpu_features/LICENSE",
        "af272c1b4dd08dd61d43e001d3134119d03ca7a2b057a64f7355fdf27fbea3dd",
        (("deps/cpu_features/CMakeLists.txt", "073745e7eb1dfe8194d2d79b6f64d7f089dafcc9b59d28f57879104a397f6b94"),),
        "CMake가 CpuFeatures 0.8.0을 명시합니다. 이 폴더에는 Apache 2.0 원문이 있습니다.",
        "상위 패키지와 CpuFeatures를 구분하고 하위 원문, 추가 고지와 변경 내역을 확인하세요.",
    ),
    _Candidate(
        _UNDICI, "lib/web/fetch/LICENSE",
        "a21d6c8d3fc631198b97e57584697f7f9c37805c71c6cf9a12e4442b40394b88",
        (("lib/web/fetch/index.js", "de99d1d1944b747c6428a73f8ad72f687c1c66a568af5aaae90c9dd22aaa2aa7"),),
        "fetch의 index.js가 undici-fetch를 출처로 표시하고 같은 폴더에 Ethan Arrowood의 MIT 고지가 있습니다.",
        "fetch 코드의 출처와 고지를 함께 기록하고 상위 undici 고지와 별도로 대조하세요.",
    ),
)


def _nearest(rows, candidate):
    parent = candidate.parent
    matches = [row for row in rows if row.get("group") == "Mac 학생 IDE"
               and row["location"].endswith("/package.json")
               and candidate.location.startswith(row["location"].removesuffix("package.json"))]
    nearest = max((len(row["location"]) for row in matches), default=0)
    owners = [row for row in matches if len(row["location"]) == nearest]
    if (len(owners) != 1 or owners[0]["location"] != parent.root + "package.json"
            or (owners[0]["name"], owners[0]["version"]) != (parent.name, parent.version)):
        raise ValueError("검토 목록의 상위 패키지 경로와 버전을 확인하세요.")


def _inspect(candidate, read_ide, read_review):
    evidence = []

    def verify(source, path, digest):
        data = (read_ide if source == "ide" else read_review)(path)
        if not isinstance(data, bytes) or sha256(data).hexdigest() != digest:
            raise ValueError(f"분류 근거 파일이 검토본과 다릅니다. {path}")
        evidence.append(dict(source=source, path=path, sha256=digest))
        return data

    original = verify("ide", candidate.location, candidate.digest)
    if original != verify("review", candidate.original, candidate.digest):
        raise ValueError("IDE 파일과 검토용 원문이 다릅니다.")
    package = candidate.parent
    manifest = json.loads(verify("ide", package.root + "package.json", package.manifest_sha256))
    if (manifest["name"], manifest["version"]) != (package.name, package.version):
        raise ValueError("설치된 패키지 이름과 버전이 다릅니다.")
    for path, digest in candidate.markers:
        verify("ide", package.root + path, digest)
    return dict(location=candidate.location, name=f"{package.name} {package.version}",
                category=candidate.category, finding=candidate.finding, action=candidate.action, evidence=evidence)


def assess(report: dict, read_ide, read_review, *, baseline_1020=False) -> list[dict]:
    """Return observations in report order only if all ten path/notice pairs agree."""
    release = "R10.20" if baseline_1020 is True else "R10.19"
    if (type(baseline_1020) is not bool or report.get("release") != release
            or report.get("schema") != "autograde.semester-review.v1"):
        raise ValueError(f"{release} 학기 검토 보고서를 확인하세요.")
    expected = {item.location: item for item in _CANDIDATES}
    ordered = []
    try:
        if baseline_1020 and not (report["ide_summary"]["extension"] == report["payload"]["ide_version"] == "0.5.38"
                                  and report["license_review_complete"] is report["production_approved"] is False):
            raise ValueError("R10.20 IDE 버전과 검토 상태를 확인하세요.")
        for location, original in report["unassigned"]:
            candidate = expected.pop(location)
            if original != candidate.original:
                raise ValueError("고지 원문 연결이 검토본과 다릅니다.")
            _nearest(report["rows"], candidate)
            ordered.append(candidate)
        if expected:
            raise ValueError("분류할 경로가 누락됐습니다.")
        return [_inspect(item, read_ide, read_review) for item in ordered]
    except (AttributeError, KeyError, TypeError, OSError) as error:
        raise ValueError("검토 목록과 분류 근거 파일을 확인하세요.") from error
