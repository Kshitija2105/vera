"""Usage: python make_submission.py path/to/expanded  -> submission.jsonl"""
import json, pathlib, sys
from bot import compose

root = pathlib.Path(sys.argv[1])
load = lambda folder, key: json.loads((root / folder / f"{key}.json").read_text(encoding="utf-8"))
with open("submission.jsonl", "w", encoding="utf-8") as f:
    for p in json.loads((root / "test_pairs.json").read_text())["pairs"]:
        m = load("merchants", p["merchant_id"])
        c = load("customers", p["customer_id"]) if p["customer_id"] else None
        out = compose(load("categories", m["category_slug"]), m, load("triggers", p["trigger_id"]), c)
        f.write(json.dumps({"test_id": p["test_id"], **out}, ensure_ascii=False) + "\n")
