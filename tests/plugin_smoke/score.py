"""Full-corpus command for the independent consumer fixture."""

import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent
    mode = json.loads((root / "candidate.json").read_text())["match"]
    if mode not in {"exact", "casefold"}:
        raise ValueError("Unsupported match mode")
    rows = []
    for case in json.loads((root / "cases.json").read_text()):
        word = case["word"] if mode == "exact" else case["word"].casefold()
        result = "issue" if word == "bug" else "general"
        rows.append({"id": case["id"], "output": result, "pass": result == case["gold"]})
    report = json.dumps({"match": mode, "rows": rows})
    evidence = root / "eval"
    evidence.mkdir(exist_ok=True)
    with (evidence / "scores.jsonl").open("a") as stream:
        print(report, file=stream)
    print(report)


if __name__ == "__main__":
    main()
