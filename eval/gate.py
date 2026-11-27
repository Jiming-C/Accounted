"""
eval/gate.py

The scoreboard gate (AGENTS.md section 6). Runs the matcher in oracle mode on
every dataset in eval/baseline_score.json, scores it, and compares the numbers
with the baseline. A PR is blocked when wrong merges go up on any dataset.
Everything else is reported, not enforced.

    python -m eval.gate                    # compare and print the comment
    python -m eval.gate --comment out/gate/comment.md
    python -m eval.gate --write-baseline   # rewrite eval/baseline_score.json from this run

Exit code 1 means blocked.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from eval.scoreboard import score

BASELINE_PATH = Path("eval/baseline_score.json")
DATA_DIR = Path("generator/data")
SYSTEM = "matcher"
MODE = "oracle"

# (label, getter, which direction is better)
METRICS = [
    ("Wrong merges", lambda s: s["wrong_merges"], "lower"),
    ("Missed pairs", lambda s: s["missed_duplicate_pairs"], "lower"),
    ("Pairwise F1", lambda s: s["pairwise"]["f1"], "higher"),
    ("Still-missing error", lambda s: s["still_missing"]["error"], "closer to 0"),
    ("Review items", lambda s: s["review_load"]["open_items"], "lower"),
]


def run_dataset(dataset_dir: Path, out_dir: Path) -> dict:
    """Run the matcher on one dataset and return its scoreboard."""
    from matching.run import run as run_matcher

    with redirect_stdout(StringIO()):
        candidate_pairs = run_matcher(dataset_dir=dataset_dir, mode=MODE, out_dir=out_dir)
    produced = out_dir / dataset_dir.name
    with open(dataset_dir / "answer_key.json") as f:
        answer_key = json.load(f)
    with open(produced / "cases.json") as f:
        cases = json.load(f)
    with open(produced / "review_queue.json") as f:
        review_queue = json.load(f)
    return score(
        cases_data=cases,
        answer_key=answer_key,
        system=SYSTEM,
        mode=MODE,
        review_queue=review_queue,
        dataset_name=dataset_dir.name,
        candidate_pairs=candidate_pairs,
    )


def run_all(names: list[str], data_dir: Path, out_dir: Path) -> tuple[dict, dict]:
    """Scoreboards by dataset name, and errors by dataset name for any that failed."""
    current, errors = {}, {}
    for name in names:
        dataset_dir = data_dir / name
        if not (dataset_dir / "answer_key.json").exists():
            errors[name] = f"`{dataset_dir}/answer_key.json` is missing"
            continue
        try:
            current[name] = run_dataset(dataset_dir, out_dir)
        except Exception as e:  # report it on the PR instead of crashing the step
            errors[name] = f"{type(e).__name__}: {e}"
    return current, errors


def compare(baseline: dict, current: dict, errors: dict) -> dict:
    """
    Compare per-dataset scoreboards with the baseline.

    Returns {"blocked": [...], "changed": bool, "rows": [...]}, where each row is
    {"dataset", "cells": [(base, now), ...], "error"}.
    """
    blocked, rows, changed = [], [], False
    for name in sorted(baseline):
        base = baseline[name]
        if name in errors or name not in current:
            blocked.append(f"`{name}` didn't score: {errors.get(name, 'no output')}")
            rows.append({"dataset": name, "cells": None, "error": errors.get(name, "no output")})
            continue
        now = current[name]
        cells = [(get(base), get(now)) for _, get, _ in METRICS]
        if any(b != n for b, n in cells):
            changed = True
        if now["wrong_merges"] > base["wrong_merges"]:
            blocked.append(
                f"wrong merges went up on `{name}` ({base['wrong_merges']} → {now['wrong_merges']})"
            )
        rows.append({"dataset": name, "cells": cells, "error": None})
    return {"blocked": blocked, "changed": changed, "rows": rows}


def _cell(base, now, better: str) -> str:
    if base == now:
        return f"{now}"
    if better == "lower":
        worse = now > base
    elif better == "higher":
        worse = now < base
    else:
        worse = abs(now) > abs(base)
    text = f"{base} → {now}"
    return f"**{text}**" if worse else text


def render_comment(result: dict, baseline_changed: bool = False) -> str:
    lines = ["### Scoreboard (matcher, oracle mode)", ""]
    if result["blocked"]:
        lines.append("**Blocked.** A PR can't add wrong merges (AGENTS.md section 6):")
        lines += [f"- {b}" for b in result["blocked"]]
    elif result["changed"]:
        lines.append(
            "No new wrong merges. The numbers changed, so update `eval/baseline_score.json` "
            "in this PR and say so in the description: `python -m eval.gate --write-baseline`."
        )
    else:
        lines.append("No new wrong merges. Same numbers as `eval/baseline_score.json`.")
    if baseline_changed:
        lines += ["", "This PR changes `eval/baseline_score.json`, so the eval owners check the new numbers."]
    lines += [
        "",
        "| Dataset | " + " | ".join(label for label, _, _ in METRICS) + " |",
        "|---" * (len(METRICS) + 1) + "|",
    ]
    for row in result["rows"]:
        if row["cells"] is None:
            lines.append(f"| {row['dataset']} | " + " | ".join(["error"] * len(METRICS)) + " |")
            continue
        cells = [_cell(b, n, better) for (b, n), (_, _, better) in zip(row["cells"], METRICS)]
        lines.append(f"| {row['dataset']} | " + " | ".join(cells) + " |")
    lines += ["", "Bold means worse than the baseline. Only wrong merges block a merge."]
    return "\n".join(lines) + "\n"


def _baseline_changed(base_ref: str | None) -> bool:
    if not base_ref:
        return False
    try:
        out = subprocess.run(
            ["git", "diff", "--name-only", f"{base_ref}...HEAD", "--", str(BASELINE_PATH)],
            capture_output=True, text=True, check=True,
        ).stdout
        return bool(out.strip())
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the matcher's scoreboard with the baseline.")
    parser.add_argument("--baseline", default=str(BASELINE_PATH))
    parser.add_argument("--data-dir", default=str(DATA_DIR))
    parser.add_argument("--out-dir", default="out/gate")
    parser.add_argument("--comment", help="Write the PR comment (Markdown) to this file.")
    parser.add_argument("--base-ref", help="Git ref of the PR base, e.g. origin/main.")
    parser.add_argument("--write-baseline", action="store_true",
                        help="Rewrite the baseline from this run instead of comparing.")
    args = parser.parse_args(argv)

    baseline_path = Path(args.baseline)
    with open(baseline_path) as f:
        baseline_file = json.load(f)
    names = sorted(baseline_file["datasets"])

    current, errors = run_all(names, Path(args.data_dir), Path(args.out_dir))

    if args.write_baseline:
        if errors:
            print("Not writing the baseline, these datasets failed:", errors, file=sys.stderr)
            return 1
        baseline_file["datasets"] = current
        with open(baseline_path, "w") as f:
            json.dump(baseline_file, f, indent=2)
            f.write("\n")
        for name, sb in current.items():
            print(f"{name}: wrong merges {sb['wrong_merges']}, pairwise F1 {sb['pairwise']['f1']}")
        print(f"Written: {baseline_path}")
        return 0

    result = compare(baseline_file["datasets"], current, errors)
    comment = render_comment(result, baseline_changed=_baseline_changed(args.base_ref))
    print(comment)
    if args.comment:
        Path(args.comment).parent.mkdir(parents=True, exist_ok=True)
        Path(args.comment).write_text(comment)
    return 1 if result["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
