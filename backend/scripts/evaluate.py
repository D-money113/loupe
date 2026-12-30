"""Measure accuracy on your own labelled pictures.

    python scripts/evaluate.py folder/real folder/ai      # two folders you made
    python scripts/evaluate.py --sample 60                # a small public test set (OpenFake)

OpenFake is licensed for non-commercial use. Its pictures are only scored here, not kept.
"""
import json
import statistics
import sys
import tempfile
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.detectors.models import hub  # noqa: E402
from app.pipeline import analyze  # noqa: E402


generators: dict[str, str] = {}  # which generator made each sample picture


def sample(count: int, folder: Path) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = {"real": [], "ai": []}
    api = "https://datasets-server.huggingface.co/"
    name = "ComplexDataLab/OpenFake"
    split = next(s for s in json.load(urllib.request.urlopen(f"{api}splits?dataset={name}"))["splits"] if s["split"] == "test")
    step = max(100, 24000 // max(1, count // 20))
    start = int(sys.argv[sys.argv.index("--start") + 1]) if "--start" in sys.argv else 0  # change it for fresh pictures
    for offset in range(start, 24000 * 2, step):
        q = urllib.parse.urlencode({"dataset": name, "config": split["config"], "split": "test", "offset": offset, "length": 20})
        try:
            rows = json.load(urllib.request.urlopen(f"{api}rows?{q}", timeout=60))["rows"]
        except Exception as exc:
            print("skipped", offset, exc)
            continue
        for item in rows:
            row = item["row"]
            kind = "real" if str(row.get("label")).lower() in {"real", "0"} else "ai"
            if len(found[kind]) >= count // 2:
                continue
            path = folder / f"{kind}-{item['row_idx']}"
            generators[path.name] = str(row.get("model") or "")
            path.write_bytes(urllib.request.urlopen(row["image"]["src"], timeout=60).read())
            found[kind].append(path)
        if min(map(len, found.values())) >= count // 2:
            break
    return found


def main() -> None:
    if sys.argv[1:2] == ["--sample"]:
        folder = Path(tempfile.mkdtemp())
        groups = sample(int(sys.argv[2]), folder)
    else:
        groups = {"real": sorted(Path(sys.argv[1]).iterdir()), "ai": sorted(Path(sys.argv[2]).iterdir())}
    hub.start()
    hub.ready.wait()
    print("Models:", hub.status(), hub.errors)
    for truth, paths in groups.items():
        verdicts, seconds, per_model = Counter(), [], {}
        for path in paths:
            try:
                r = analyze(path, path.name, lambda *a: None)
            except Exception as exc:
                verdicts[f"failed: {exc}"] += 1
                continue
            verdicts[r["verdict"]] += 1
            seconds.append(r["seconds"])
            if "--each" in sys.argv:  # one line per file, for tuning the weights
                print("ROW", truth, r["ai_probability"], *[m["ai_probability"] for m in r["models"]], r["verdict"],
                      generators.get(path.name, "").replace(" ", "_"), min(r["media"]["width"], r["media"]["height"]))
            for m in r["models"]:
                per_model.setdefault(m["name"], []).append(m["ai_probability"] >= 50)
        print(f"\n{truth.upper()} ({len(paths)} files): {dict(verdicts)}")
        for name, hits in per_model.items():
            print(f"  {name}: called {sum(hits)} of {len(hits)} AI")
        if seconds:
            print(f"  typical time: {statistics.median(seconds)} s")


if __name__ == "__main__":
    main()
