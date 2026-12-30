"""Download the detection models ahead of time: python scripts/download_models.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.detectors.models import FACE_FILE, FACE_REPO, SPECS, ModelRunner, fetch  # noqa: E402

failed = 0
for spec in SPECS:
    try:
        ModelRunner(spec, fetch(spec.repo, spec.filename))
        print(f"OK      {spec.name}")
    except Exception as exc:
        failed += 1
        print(f"FAILED  {spec.name}: {exc}")
try:
    fetch(FACE_REPO, FACE_FILE)
    print("OK      YuNet face detector")
except Exception as exc:
    failed += 1
    print(f"FAILED  YuNet face detector: {exc}")
sys.exit(1 if failed else 0)
