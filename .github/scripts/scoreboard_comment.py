#!/usr/bin/env python3
"""Keep one scoreboard comment on the PR up to date.

Run by .github/workflows/pr-check.yml after eval/gate.py writes the comment.
"""
import sys
from pathlib import Path

from pr_check import upsert_comment

MARKER = "<!-- scoreboard -->"

if __name__ == "__main__":
    upsert_comment(f"{MARKER}\n{Path(sys.argv[1]).read_text()}", marker=MARKER)
