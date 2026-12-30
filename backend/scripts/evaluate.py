"""Measure accuracy on labelled pictures.

    python scripts/evaluate.py folder/real folder/ai           # two folders you made
    python scripts/evaluate.py --public test --count 300       # public pictures, 300 real and 300 AI

The public pictures come only from sets whose licenses allow commercial use. They are
scored in a temporary folder and never copied into Loupe:

* AI:   Rapidata preference sets on Hugging Face (CDLA-Permissive-2.0), 10+ generators
* Real: DOCCI (CC BY 4.0, photos taken by its authors) and
        Open Images validation (photos listed as CC BY 2.0)

They are split in two by a hash of the prompt or file name. Set the curves in
app/detectors/models.py with "tune" only, and report accuracy from "test" only.
Add --each for one line per picture.
"""
import argparse
import csv
import hashlib
import io
import json
import statistics
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.detectors.models import hub  # noqa: E402
from app.pipeline import analyze  # noqa: E402

AI_SETS = ("Rapidata/HunyuanImage-2.1_t2i_human_preference", "Rapidata/Seedream-3_t2i_human_preference",
           "Rapidata/human-style-preferences-images")
DOCCI = "https://storage.googleapis.com/docci/data/docci_images.tar.gz"
OPEN_IMAGES = "https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv"
OPEN_IMAGES_FILE = "https://open-images-dataset.s3.amazonaws.com/validation/{}.jpg"

source: dict[str, str] = {}  # generator or photo collection of each public picture


def half(text: str) -> str:
    return "tune" if hashlib.sha256(text.encode()).digest()[0] % 2 else "test"


def get(url: str, timeout: int = 60):
    """Open an address. When a site says "too many requests", wait as long as it asks."""
    for attempt in range(8):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Loupe evaluation"}), timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == 7:
                raise
            asked = exc.headers.get("Retry-After", "")
            time.sleep(min(300, int(asked) if asked.isdigit() else 30 * (attempt + 1)))


def ai_pictures(part: str, count: int, folder: Path) -> list[Path]:
    api = "https://datasets-server.huggingface.co/"
    found, seen, per_model = [], set(), Counter()
    most = max(1, count // 10)  # keep one generator from dominating
    for name in AI_SETS:
        try:
            splits = json.load(get(f"{api}splits?dataset={urllib.parse.quote(name, safe='')}"))["splits"]
            size = json.load(get(f"{api}size?dataset={urllib.parse.quote(name, safe='')}"))["size"]["dataset"]["num_rows"]
        except Exception as exc:
            print("skipped", name, exc)
            continue
        print(name, size, "rows")
        for offset in range(0, size, max(40, size // 40)):
            if len(found) >= count:
                return found
            q = urllib.parse.urlencode({"dataset": name, "config": splits[0]["config"], "split": splits[0]["split"],
                                        "offset": offset, "length": 20})
            time.sleep(2)  # the service is free and shared
            try:
                rows = json.load(get(f"{api}rows?{q}"))["rows"]
            except Exception as exc:
                print("skipped", name, offset, exc)
                continue
            for item in rows:
                row = item["row"]
                if half(str(row.get("prompt"))) != part:
                    continue
                for n in "12":
                    model = str(row.get(f"model{n}") or "unknown")
                    if per_model[model] >= most or len(found) >= count or not isinstance(row.get(f"image{n}"), dict):
                        continue
                    try:
                        data = get(row[f"image{n}"]["src"]).read()
                    except Exception:
                        continue
                    digest = hashlib.sha256(data).hexdigest()[:16]
                    if digest in seen:  # the same picture appears in several comparisons
                        continue
                    seen.add(digest)
                    per_model[model] += 1
                    path = folder / f"ai-{digest}"
                    path.write_bytes(data)
                    source[path.name] = model
                    found.append(path)
    return found[:count]


def real_pictures(part: str, count: int, folder: Path) -> list[Path]:
    found: list[Path] = []
    with tarfile.open(fileobj=get(DOCCI, 120), mode="r|gz") as archive:  # read only as much as needed
        for member in archive:
            if len(found) >= count // 2:
                break
            if not member.isfile() or not member.name.lower().endswith((".jpg", ".jpeg")) or half(Path(member.name).name) != part:
                continue
            path = folder / f"docci-{Path(member.name).stem}"
            path.write_bytes(archive.extractfile(member).read())
            source[path.name] = "DOCCI"
            found.append(path)
    rows = csv.DictReader(io.TextIOWrapper(get(OPEN_IMAGES, 120), "utf-8"))
    for row in rows:
        if len(found) >= count:
            break
        if "creativecommons.org/licenses/by/2.0" not in row["License"] or half(row["ImageID"]) != part:
            continue
        try:
            data = get(OPEN_IMAGES_FILE.format(row["ImageID"])).read()
        except Exception:
            continue
        path = folder / f"openimages-{row['ImageID']}"
        path.write_bytes(data)
        source[path.name] = "Open_Images"
        found.append(path)
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="*", type=Path, help="a folder of real pictures, then a folder of AI pictures")
    parser.add_argument("--public", choices=("tune", "test"))
    parser.add_argument("--count", type=int, default=60, help="public pictures of each kind")
    parser.add_argument("--each", action="store_true")
    args = parser.parse_args()
    if args.public:
        folder = Path(tempfile.mkdtemp())
        groups = {"real": real_pictures(args.public, args.count, folder), "ai": ai_pictures(args.public, args.count, folder)}
    elif len(args.folders) == 2:
        groups = {"real": sorted(args.folders[0].iterdir()), "ai": sorted(args.folders[1].iterdir())}
    else:
        parser.error("give two folders, or --public tune or --public test")
    hub.start()
    hub.ready.wait()
    print("Models:", hub.status(), hub.errors)
    for truth, paths in groups.items():
        verdicts, by_source, seconds, per_model = Counter(), {}, [], {}
        for path in paths:
            try:
                r = analyze(path, path.name, lambda *a: None)
            except Exception as exc:
                verdicts[f"failed: {exc}"] += 1
                continue
            verdicts[r["verdict"]] += 1
            seconds.append(r["seconds"])
            origin = source.get(path.name, "").replace(" ", "_")
            by_source.setdefault(origin, Counter())[r["verdict"]] += 1
            if args.each:
                print("ROW", truth, r["ai_probability"], *[m["ai_probability"] for m in r["models"]], r["verdict"], origin,
                      min(r["media"]["width"], r["media"]["height"]))
            for m in r["models"]:
                per_model.setdefault(m["name"], []).append(m["ai_probability"] >= 50)
        print(f"\n{truth.upper()} ({len(paths)} files): {dict(verdicts)}")
        for name, hits in per_model.items():
            print(f"  {name}: called {sum(hits)} of {len(hits)} AI")
        for origin, tally in sorted(by_source.items()):
            print(f"  {origin or 'your files'}: {dict(tally)}")
        if seconds:
            print(f"  typical time: {statistics.median(seconds)} s")


if __name__ == "__main__":
    main()
