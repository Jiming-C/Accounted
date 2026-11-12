#!/usr/bin/env python3
"""Open this week's checkpoint issue, tag the team, and close last week's.

Run by .github/workflows/weekly-checkpoint.yml every Sunday evening, or by hand
from the Actions tab. The team comes from the "Team:" line in AGENTS.md, and the
week comes from the milestone due on or after today (US Eastern).
"""
import datetime as dt
import json
import os
import re
import subprocess

REPO = os.environ["GITHUB_REPOSITORY"]
LABEL = "checkpoint"


def run(*args, stdin=None):
    return subprocess.run(args, check=True, capture_output=True, text=True, input=stdin).stdout


def gh_json(*args):
    return json.loads(run("gh", *args))


def team():
    line = next((l for l in open("AGENTS.md", encoding="utf-8") if l.startswith("Team:")), "")
    logins = re.findall(r"@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)", line)
    # Skip @all and placeholders like @LOGIN3.
    return [l for l in logins if l != "all" and not l.isupper()]


def today_eastern():
    # Close enough for a weekly job: Eastern is UTC-5 in winter, UTC-4 in summer.
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()


def milestones():
    ms = gh_json("api", f"repos/{REPO}/milestones?state=all&per_page=100")
    ms = [m for m in ms if m.get("due_on")]
    for m in ms:
        m["due"] = dt.date.fromisoformat(m["due_on"][:10])
    return sorted(ms, key=lambda m: m["due"])


def issue_lines(title):
    issues = gh_json("issue", "list", "--repo", REPO, "--milestone", title, "--state", "all",
                     "--limit", "100", "--json", "number,title,state,assignees")
    issues.sort(key=lambda i: i["number"])
    lines = []
    for i in issues:
        box = "x" if i["state"] == "CLOSED" else " "
        who = " ".join(f"@{a['login']}" for a in i["assignees"]) or "unassigned"
        lines.append(f"- [{box}] #{i['number']} {i['title']} ({who})")
    done = sum(1 for i in issues if i["state"] == "CLOSED")
    return lines, done, len(issues)


def main():
    today = today_eastern()
    ms = milestones()
    upcoming = [m for m in ms if m["due"] >= today]
    if not upcoming:
        print("No milestones left. Nothing to do.")
        return
    this_week = upcoming[0]
    next_week = upcoming[1] if len(upcoming) > 1 else None

    title = f"Checkpoint {today.isoformat()}: {this_week['title']}"
    open_checkpoints = [c for c in gh_json("issue", "list", "--repo", REPO, "--label", LABEL, "--state", "open",
                                           "--json", "number,title")
                        if c["title"].startswith("Checkpoint ")]
    if any(c["title"] == title for c in open_checkpoints):
        print(f"'{title}' is already open. Nothing to do.")
        return

    # Open issues left in milestones that are already past due.
    overdue = []
    for m in ms:
        if m["due"] < today:
            for line in issue_lines(m["title"])[0]:
                if line.startswith("- [ ]"):
                    overdue.append(f"{line} from {m['title']}, due {m['due']:%a %b %-d}")

    # Reply by noon the next weekday: Monday for the Sunday run.
    reply_by = today + dt.timedelta(days=1)
    while reply_by.weekday() >= 5:
        reply_by += dt.timedelta(days=1)

    lines, done, total = issue_lines(this_week["title"])
    body = [
        " ".join(f"@{t}" for t in team()),
        "",
        f"Reply by **{reply_by:%a %b %-d} at noon** with:",
        "- **Done:** what merged this week (link the PRs)",
        "- **Next:** what you're doing this week",
        "- **Blocked:** what you need, and from whom",
        "- **Scoreboard:** the latest numbers, once `eval/` has them",
        "",
        *([f"### Overdue: {len(overdue)} open from past weeks", *overdue, ""] if overdue else []),
        f"### {this_week['title']}: {done} of {total} done (due {this_week['due']:%a %b %-d})",
        *(lines or ["- No issues in this milestone."]),
    ]
    if next_week:
        next_lines, _, _ = issue_lines(next_week["title"])
        body += ["", f"### Coming up: {next_week['title']} (due {next_week['due']:%a %b %-d})",
                 *(next_lines or ["- No issues yet."])]
    body += ["", f"If anything is behind, the lead decides by {reply_by:%A} what moves or gets cut. "
                 "The plan is in `docs/PLAN.md`."]

    if os.environ.get("DRY_RUN"):
        print(f"[dry run] would open '{title}' and close {[c['number'] for c in open_checkpoints]}\n")
        print("\n".join(body))
        return

    url = run("gh", "issue", "create", "--repo", REPO, "--title", title, "--label", LABEL,
              "--body-file", "-", stdin="\n".join(body) + "\n").strip()
    number = url.rsplit("/", 1)[-1]
    print(f"Opened {url}")

    for c in open_checkpoints:
        run("gh", "issue", "close", str(c["number"]), "--repo", REPO, "--reason", "completed",
            "--comment", f"Replaced by #{number}.")
        print(f"Closed #{c['number']}")


if __name__ == "__main__":
    main()
