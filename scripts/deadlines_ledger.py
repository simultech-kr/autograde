"""Operate the supplier register for new school shipments and retain old records."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.deadlines_school.registry import issuer
    raise SystemExit(issuer.main())
