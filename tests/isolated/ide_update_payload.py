"""Synthetic storage calls executed by each stopped installation's own Python."""
import inspect
import json
from pathlib import Path
import subprocess


def _payload(course, assignment, seed):
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256
    from io import BytesIO
    from pathlib import Path
    import json
    import zipfile

    from autograde.extension_distribution import ExtensionDistribution
    from autograde.learning_checkpoints import LearningCheckpointStore
    from autograde.platform_bundle import BundleStore
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    paths = AppPaths(Path.cwd() / "data")
    state = PlatformStateStore(paths.database, initialize=False)
    extensions = ExtensionDistribution(state, paths.root / "ide-extensions")
    store = LearningCheckpointStore(paths.database.with_name("state.sqlite3.learning-checkpoints"),
                                    BundleStore(paths.bundles))
    scope = dict(course_key=course, assignment_id=assignment, student_identity=sha256(b"qa-seat").hexdigest())
    if seed:
        raw = BytesIO()
        with zipfile.ZipFile(raw, "w") as archive:
            archive.writestr("extension/package.json", json.dumps(dict(
                publisher="school", name="qa", version="1.0.0", engines={"vscode": "^1.80.0"})))
            archive.writestr("extension.vsixmanifest", '<PackageManifest><Metadata><Identity Publisher="school" '
                             'Id="qa" Version="1.0.0" TargetPlatform="universal"/></Metadata></PackageManifest>')
            archive.writestr("extension/main.js", "module.exports = {}")
        release = extensions.upload(course, raw.getvalue(), "qa.vsix", "synthetic")
        extensions.publish(course, release["release_id"], "synthetic")
        code = paths.root.parent.parent / "sample-editor"
        code.mkdir()
        uploads = BundleStore(code.parent / "sample-uploads")
        initial = datetime.now(timezone.utc) - timedelta(minutes=2)
        for n in range(2):
            (code / "main.py").write_text(f"print({n})\n")
            data = uploads.create_from_directory(code, kind="submission").path.read_bytes()
            saved = store.save(**scope, idempotency_key=f"synthetic-recovery-{n}",
                               source=BytesIO(data), content_length=len(data),
                               clock=lambda: initial + timedelta(minutes=n), authorize=lambda: None)
            assert not saved["replayed"]
    published, = extensions.list_for_student(course)
    package, _ = extensions.package_for_student(course, published["release_id"])
    digest = sha256(package.read_bytes()).hexdigest()
    if seed:
        assert digest == sha256(raw.getvalue()).hexdigest()
    checkpoints = store.history(**scope)["checkpoints"]
    assert len(checkpoints) == 2
    versions = []
    for item in checkpoints:
        path, info = store.download(**scope, checkpoint_id=item["checkpoint_id"])
        assert info == item and sha256(path.read_bytes()).hexdigest() == item["archive_sha256"]
        versions.append([item["checkpoint_id"], item["archive_sha256"]])
    assert versions[0][1] != versions[1][1]
    return [published["release_id"], digest, versions]


def inspect_files(root: Path, course, assignment, *, seed=False):
    # No fixture directory is added to the server's import path.
    source = inspect.getsource(_payload) + (
        "\nimport sys, json\nprint(json.dumps(_payload(sys.argv[1], sys.argv[2], sys.argv[3] == 'seed')))"
    )
    result = subprocess.run([root / ".venv/bin/python", "-IB", "-c", source, course, assignment,
                             "seed" if seed else "verify"], cwd=root, stdin=subprocess.DEVNULL,
                            check=True, stdout=subprocess.PIPE, timeout=60)
    return json.loads(result.stdout)
