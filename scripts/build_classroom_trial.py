"""Keep the operator launcher separate from credentials, dependency downloads and student files."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import runpy
import stat
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
CURRENT = "R10.10"  # Last release of this historical classroom launcher.
SUPPORTED = ("R9.5", "R9.8", "R10.4", "R10.8", CURRENT)


def _table_renderer(source: bytes, legacy: bytes) -> bytes:
    """R10.10 added one table check to the pinned R10.8 renderer, before web trials existed."""
    start = source.index(b"# BEGIN R10.10 classroom\n")
    checks = source.index(b'RELEASE_CHECKS["R10.10"] = ', start)
    entry = source[start:source.index(b"\n", checks) + 1]
    # Keep the original helper, omitting the later web text substitutions.
    helper = source.index(b"def legacy_renderer(", checks)
    before = source[helper:source.index(b"    legacy = re.sub(", helper)]
    end = b"# END R10.10 classroom\n"
    after = source[source.index(b"    if not begin or not end", helper):source.index(end, helper) + len(end)]
    if not legacy.startswith(source[:start]):
        raise ValueError("Unexpected R10.10 renderer layout")
    return (legacy[:start] + entry + b"\n\n" + before + b"    legacy = prefix + suffix\n"
            + after + legacy[start:])


def build(output: Path, *, release: str = CURRENT) -> str:
    output = output.absolute()
    if (output.suffix != ".pyz" or output.parent.resolve() != output.parent or os.path.lexists(output)):
        raise ValueError("Choose a new .pyz file under a regular directory")
    renderer = runpy.run_path(str(HERE / "render_python_capacity.py"))
    releases = renderer["RELEASES"]
    matches = [(kit, runner) for kit, (tag, runner) in releases.items() if tag == release]
    if release not in SUPPORTED or len(matches) != 1:
        raise ValueError("The launcher and capacity report must use the same reviewed release.")
    kit, expected = matches[0]
    if release == "R10.10":
        # This archived pair uses its own Check.pyz, verified again by stage_package
        # at runtime. A checkout's present-day acceptance runner is a different product.
        pins = runpy.run_path(str(HERE / "build_python_evaluation.py"))["R1010_DIGESTS"]
        if (kit, expected) != (pins["Autograde-Institution-Python.tar.gz"], pins["Autograde-Check.pyz"]):
            raise ValueError("R10.10 kit or classroom runner does not match its release pin")
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        # Pin one pair at build time. Runtime arguments and sibling files cannot
        # select another release. Historical trials use their original Check.pyz.
        main = ("import classroom_trial as trial\n"
                f"trial.RELEASE, trial.KIT_SHA, trial.RUNNER_SHA = {(release, kit, expected)!r}\n"
                "raise SystemExit(trial.main())\n").encode()
        for target in ("__main__.py", "classroom_trial.py", "render_python_capacity.py"):
            script = HERE / target
            if target != "__main__.py" and (script.is_symlink() or not script.is_file()):
                raise ValueError("Missing classroom trial source")
            data = main if target == "__main__.py" else script.read_bytes()
            if target == "render_python_capacity.py":
                legacy = renderer["legacy_renderer"](data)
                data = _table_renderer(data, legacy) if release == "R10.10" else legacy
            compile(data, target, "exec", dont_inherit=True)
            item = zipfile.ZipInfo(target)
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(item, data)
    digest = hashlib.sha256(content.getvalue()).hexdigest()
    if release == "R10.10" and digest != pins["Autograde-Classroom.pyz"]:
        raise ValueError("R10.10 classroom launcher does not match its release pin")
    output.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        staged = Path(stage) / "trial.pyz"
        staged.write_bytes(content.getvalue())
        staged.chmod(0o600)
        os.link(staged, output)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release", choices=SUPPORTED, default=CURRENT)
    args = parser.parse_args()
    print(build(args.output, release=args.release))
