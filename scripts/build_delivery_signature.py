"""Build offline receiving tools or validate a five-file evaluation handoff.

The evaluation signing key never enters this tool. The only generated key is
temporary, local to the practice example and restricted to its own namespace.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/delivery_signature"
PIN = "e8c9965effd5bf96e870ffeaae257b7820f92a148fb5c04165c552dbe6875668"
PRACTICE = "autograde-practice-v1@simultech-kr"
EVALUATION = "autograde-evaluation-v1@simultech-kr"
CLI = runpy.run_path(str(SOURCE / "verify.py"))


def manifest():
    raw = (SOURCE / "delivery.json").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("검토한 배포 목록과 다릅니다.")
    return raw


def _base64(data):
    return b64encode(data).decode("ascii")


def _terminal(raw, training, *, pair=False):
    entry = "institution_pair" if pair else "verifier"
    files = {
        "__main__.py": (
            f"from base64 import b64decode\nfrom {entry} import main\n"
            f"raise SystemExit(main(b64decode('{_base64(raw)}'), practice={training!r}))\n"
        ).encode(),
        "verifier.py": (SOURCE / "verify.py").read_bytes(),
    }
    if pair:
        if training:
            raise ValueError("기관용 파일 확인에 연습용 서명을 사용할 수 없습니다.")
        files["institution_pair.py"] = (SOURCE / "institution_pair.py").read_bytes()
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as archive:
        for name, data in files.items():
            compile(data, name, "exec", dont_inherit=True)
            member = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(member, data)
    return result.getvalue()


def _institution_screen(raw, text, script):
    """Keep the institutional audience fixed across page restore and input reset."""
    rows = json.loads(raw)["artifacts"]
    if not rows or any(row["audience"] != "institution" for row in rows):
        raise ValueError("기관 전용 배포 목록이 필요합니다.")
    # Validate the entire manifest, including the filename alphabet, before rendering names.
    CLI["_select"](raw, rows[0]["name"], "institution")

    def replace(source, old, new):
        if source.count(old) != 1:
            raise ValueError("기관용 검증 화면의 서식을 확인하세요.")
        return source.replace(old, new)

    names = "".join(f'<code>{row["name"]}</code>' for row in rows)
    start = text.index('<label for="audience">')
    end = text.index("</select>", start) + len("</select>")
    text = replace(text, text[start:end],
                   '<input id="audience" type="hidden" value="institution">'
                   '<p>수령 대상 · <b>전산 담당자</b></p>' + names)
    text = replace(text, "전산 담당자에게 터미널 검증을 요청하세요.", "별도의 터미널 검증 도구를 사용하세요.")
    text = replace(text, "32MiB를 초과하면 8MiB씩 나누어 모든 구간을 대조합니다.",
                   "배포 목록에 구간별 지문이 있으면 8MiB씩 나누어 모든 구간을 대조합니다.")
    script = replace(script, "audience.value=sample ? 'student' : 'instructor';", "audience.value='institution';")
    script = replace(script, "reset(); audience.focus();", "reset(); input.focus();")
    script = replace(script, "기관 설치 평가판 또는 설치 점검 ZIP을 선택하세요.", "위 목록의 원본 파일을 선택하세요.")
    script = replace(script, "학교 전산 담당자에게 별도로 받은", "다른 경로로 확인한")
    script = replace(script, "전산 담당자에게 터미널 검증을 요청하세요.", "별도의 터미널 검증 도구를 사용하세요.")
    return text, script


def _page(raw, example=None, *, institution_only=False):
    training = example is not None
    if training and institution_only:
        raise ValueError("기관용 검증 화면에서는 연습용 서명을 사용할 수 없습니다.")
    css = (SOURCE / "verify.css").read_text(encoding="utf-8").strip()
    script = (SOURCE / "sshsig.js").read_text(encoding="utf-8").strip() + "\n"
    script += (SOURCE / "screen.js").read_text(encoding="utf-8").strip()
    script = (script.replace("{{MANIFEST}}", _base64(raw))
              .replace("{{EXAMPLE}}", json.dumps(example, sort_keys=True))
              .replace("{{NAMESPACE}}", PRACTICE if training else EVALUATION))
    if "</script" in script.lower() or "</style" in css.lower():
        raise ValueError("Unexpected inline source")
    text = (SOURCE / "verify.html").read_text(encoding="utf-8")
    if training:
        values = dict(
            MODE="연습용", SIGNER="연습용",
            TITLE="학생에게 보낼 파일이 맞나요?",
            INTRO="두 예제는 이름과 용량이 같습니다. 내용이 한 바이트 바뀌면 결과가 어떻게 달라지는지 확인하세요.",
            PRACTICE='<div class="examples"><div><b>실습 자료로 바로 연습하기</b>'
                     '<p>연습용 서명만 확인합니다. 실제 배포자 확인에는 사용할 수 없습니다.</p></div>'
                     '<div class="actions"><button id="sample-good">원본 확인</button>'
                     '<button id="sample-bad">변경 예제 확인</button></div></div>',
            TRUST='<p class="hint">내 파일을 대조하려면 같은 폴더의 Signal-Practice.html을 선택하세요. '
                  '연습용 서명과 공개키 지문은 이 페이지에 들어 있습니다.</p>',
            LIMITS="연습용 키는 이 예제 제작 중에만 사용했습니다. 기관 평가용 파일은 별도로 받은 VERIFY.html로 확인하세요.",
        )
    else:
        values = dict(
            MODE="기관 평가용", SIGNER="배포자",
            TITLE="배포 파일을 열기 전에 확인하세요",
            INTRO="받은 파일이 수령 대상과 일치하는지, 배포 후 내용이 바뀌었는지 확인합니다. 모든 검사는 이 기기에서 진행합니다.",
            PRACTICE="",
            TRUST='<label for="signature">배포 목록 서명</label>'
                  '<input id="signature" type="file" accept=".sig" aria-describedby="sig-note">'
                  '<p class="hint" id="sig-note">배포 담당자가 전달한 delivery.json.sig를 선택하세요.</p>'
                  '<label for="fingerprint">배포자 공개키 지문</label>'
                  '<input id="fingerprint" maxlength="96" autocomplete="off" autocapitalize="off" spellcheck="false" '
                  'placeholder="SHA256:…" aria-describedby="key-note">'
                  '<p class="hint" id="key-note">파일과 다른 경로로 학교에서 확인한 지문을 입력하세요. '
                  '비밀번호나 개인키는 입력하지 마세요.</p>',
            LIMITS="학교가 미리 확인한 검증 화면을 사용하세요. 수령한 파일에 동봉된 지문을 그대로 신뢰하면 배포자를 확인할 수 없습니다.",
        )
    if institution_only:
        text, script = _institution_screen(raw, text, script)
        values.update(TITLE="기관 배포 파일을 확인하세요",
                      INTRO="전산 담당자 전용입니다. 배포 목록 서명과 별도로 확인한 공개키 지문을 준비하세요. "
                            "선택한 파일은 이 기기에서만 확인합니다.")
    values.update(SCRIPT=script, STYLE=css, SCRIPT_HASH="sha256-" + _base64(sha256(script.encode()).digest()),
                  STYLE_HASH="sha256-" + _base64(sha256(css.encode()).digest()))
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    if "{{" in text:
        raise ValueError("Incomplete offline verifier")
    return text.encode("utf-8")


def _publish(output, files):
    output = Path(output).absolute()
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("기존 폴더 아래에 새 출력 경로를 지정하세요.")
    output.mkdir(mode=0o700)
    material = dict(files)
    material["SHA256SUMS"] = "".join(
        f"{sha256(raw).hexdigest()}  {name}\n" for name, raw in sorted(files.items())).encode()
    for name, raw in material.items():
        with os.fdopen(os.open(output / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(raw)
    return {name: sha256(raw).hexdigest() for name, raw in sorted(files.items())}


def build(output):
    """Independent recipients can build these two verifiers before obtaining a signature."""
    raw = manifest()
    return _publish(output, {"VERIFY.html": _page(raw), "Autograde-Verify.pyz": _terminal(raw, False),
                             "delivery.json": raw})


def practice(output):
    """Prepare a demonstration with a disposable local key, never a publisher identity."""
    raw = manifest()
    name = "Signal-Practice.html"
    code = ROOT / "examples/python-workshop/build_faculty_workshop.py"
    sample = runpy.run_path(str(code))["student_page"]()
    entry = CLI["_select"](raw, name, "student")
    if len(sample) != entry["size"] or sha256(sample).hexdigest() != entry["sha256"]:
        raise ValueError("학생 공개 예제가 검토한 버전과 다릅니다.")
    with tempfile.TemporaryDirectory(prefix="autograde-practice-") as folder:
        home = Path(folder).resolve()
        env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LC_ALL": "C", "SSH_ASKPASS_REQUIRE": "never"}
        key = home / "practice"
        args = dict(cwd=home, env=env, capture_output=True, check=True, timeout=15)
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-C", "autograde-practice",
                        "-N", "", "-f", key], stdin=subprocess.DEVNULL, **args)
        proof = subprocess.run(["/usr/bin/ssh-keygen", "-Y", "sign", "-f", key,
                                "-n", PRACTICE, "-O", "hashalg=sha512"], input=raw, **args).stdout
        pub = key.with_suffix(".pub")
        public = pub.read_bytes()
        pin = subprocess.run(["/usr/bin/ssh-keygen", "-lf", pub, "-E", "sha256"],
                             stdin=subprocess.DEVNULL, **args).stdout.decode().split()[1]
        (home / "delivery.json.sig").write_bytes(proof)
        (home / name).write_bytes(sample)
        CLI["verify"](raw, home / "delivery.json.sig", pub, pin, home / name, "student", practice=True)
    example = dict(pin=pin, proof=proof.decode("ascii"), source=_base64(sample))
    return _publish(output, {"START.html": _page(raw, example), "Autograde-Practice.pyz": _terminal(raw, True),
                             "delivery.json": raw, "delivery.json.sig": proof, "signer.pub": public,
                             "fingerprint.txt": (pin + "\n").encode(), name: sample})


def prepare(output, files, *, signature=None, public_key=None, fingerprint=None):
    """Check every approved delivery before signing, or seal externally signed evidence."""
    raw = manifest()
    paths = {p.name: p for p in files}
    records = json.loads(raw)["artifacts"]
    if len(paths) != len(files) or set(paths) != {entry["name"] for entry in records}:
        raise ValueError("검토한 교수자·학생·기관용 파일 5개를 모두 한 번씩 지정하세요.")
    for entry in records:
        CLI["_check_content"](paths[entry["name"]], entry)
    payload = {"delivery.json": raw}
    if any(x is not None for x in (signature, public_key, fingerprint)):
        if not all((signature, public_key, fingerprint)):
            raise ValueError("서명 파일과 공개키, 별도로 확인한 지문을 모두 지정하세요.")
        # Authenticate the same bytes that will be shipped. Do not export a
        # workstation identifier, e-mail or comment from the public key.
        blob = CLI["_public_key"](CLI["_read"](public_key), fingerprint)
        signed = CLI["_read"](signature)
        CLI["_authenticate"](raw, CLI["_signature"](signed, blob, EVALUATION), blob, EVALUATION)
        payload.update({"delivery.json.sig": signed, "signer.pub": f"ssh-ed25519 {_base64(blob)}\n".encode()})
    return _publish(output, payload)


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("mode", choices=["build", "practice", "prepare", "seal"])
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--artifact", action="append", type=Path)
    parser.add_argument("--signature", type=Path)
    parser.add_argument("--public-key", type=Path)
    parser.add_argument("--fingerprint")
    options = parser.parse_args(argv)
    auth = (options.signature, options.public_key, options.fingerprint)
    if ((options.mode == "seal" and not all(auth)) or (options.mode != "seal" and any(auth))
            or bool(options.artifact) != (options.mode in ("prepare", "seal"))):
        parser.error("각 배포 단계의 파일과 서명 옵션을 확인하세요.")
    try:
        if options.mode in ("build", "practice"):
            hashes = (build if options.mode == "build" else practice)(options.output)
        else:
            hashes = prepare(options.output, options.artifact, signature=options.signature,
                             public_key=options.public_key, fingerprint=options.fingerprint)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        parser.exit(1, "배포물, 검증 도구 또는 서명을 확인하지 못했습니다. 새 출력 경로와 입력 파일을 확인하세요.\n")
    print(json.dumps({"mode": options.mode, "production_approved": False, "sha256": hashes}, sort_keys=True))


if __name__ == "__main__":
    main()
