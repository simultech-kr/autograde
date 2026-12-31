"""Verify the installed .61/.62 receipt feature on every launch, including rollback."""


def inspect_receipt_files(root, number):
    """Check the installed wheel and web source on all four starts, including rollback."""
    assert number in (61, 62)
    enabled = number == 62
    python = {
        "asgi_server.py": b"_SUBMISSION_PENDING_SECONDS = 5.0",
        "operations.py": b"def _submission_request_counts",
        "operations_live_browser.py": b"data-ops-submissions",
        "operations_live_view.py": b"data-ops-submissions",
        "platform_http.py": b"def submission_event",
    }
    web = {
        "PythonSubmission.tsx": b"retryAt?:number",
        "StudentPortal.tsx": b"const automaticCheck = useRef",
    }
    for module, marker in python.items():
        installed = (root / ".venv/lib/python3.12/site-packages/autograde" / module).read_bytes()
        assert installed == (root / "source/src/autograde" / module).read_bytes()
        assert (marker in installed) is enabled
    for module, marker in web.items():
        source = (root / "source/web/src/features/student" / module).read_bytes()
        assert (marker in source) is enabled
    return dict(receipt_recovery_enabled=enabled, server_modules_checked=len(python),
                student_modules_checked=len(web))
