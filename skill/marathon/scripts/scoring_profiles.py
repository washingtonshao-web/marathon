"""Optional: write templates/scoring/<format>.json from an exported list of scoring profiles.

Most people edit templates/scoring/*.json directly. This helper reads a folder of exported profile records (one JSON
object per file, with the fields of templates/scoring/<format>.json) and writes them back:
    python scoring_profiles.py <dir>
"""
import json, pathlib, sys
SRC = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
if SRC is None or not SRC.is_dir():
    raise SystemExit("usage: scoring_profiles.py <folder of exported profiles>")
OUT = pathlib.Path(__file__).resolve().parent.parent / "templates" / "scoring"
for f in sorted(SRC.glob("*.json")):
    data = json.loads(f.read_text(encoding="utf-8"))
    fmt = data.get("format") or f.stem
    (OUT / f"{fmt}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", OUT / f"{fmt}.json")
