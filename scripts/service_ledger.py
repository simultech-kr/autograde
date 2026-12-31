"""Use the existing supplier ledger for institution evaluation orders at 81c570880dc0."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.service_school.registry import issuer
    raise SystemExit(issuer.main())
