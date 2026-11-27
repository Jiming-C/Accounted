#!/usr/bin/env python3
"""Check a PR against the team rules in AGENTS.md and decide whether it can merge on its own.

Run by .github/workflows/pr-check.yml. Writes decision=merge|review|hold|fail to
$GITHUB_OUTPUT, keeps one status comment on the PR up to date, and exits 1 when
the PR breaks a rule.

This is a convenience, not a lock. Anyone with write access can still push to
main, so it only helps people who follow the rules.
"""
import fnmatch
import json
import os
import re
import subprocess
import sys

REPO = os.environ["GITHUB_REPOSITORY"]
PR = os.environ["PR_NUMBER"]
BASE = os.environ.get("BASE_REF") or "main"
MARKER = "<!-- pr-check -->"
BOT = "github-actions[bot]"


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def gh_json(*args):
    return json.loads(run("gh", *args))


def codeowners():
    """(pattern, [owners]) pairs from the base branch's CODEOWNERS, in file order."""
    text = run("git", "show", f"origin/{BASE}:.github/CODEOWNERS")
    rules = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        pattern, *owners = line.split()
        rules.append((pattern, [o.lstrip("@") for o in owners]))
    return rules


def matches(pattern, path):
    if pattern == "*":
        return True
    anchored = pattern.startswith("/")
    p = pattern.lstrip("/")
    if p.endswith("/"):
        return path.startswith(p) if anchored else f"/{p}" in f"/{path}"
    if anchored:
        return fnmatch.fnmatch(path, p) or path.startswith(p + "/")
    return fnmatch.fnmatch(path, p) or fnmatch.fnmatch(path.rsplit("/", 1)[-1], p)


def owners_for(path, rules):
    """Owners of the last matching line, like GitHub. An empty list means no owner."""
    found = []
    for pattern, owners in rules:
        if matches(pattern, path):
            found = owners
    return found


def upsert_comment(body, marker=MARKER):
    comments = gh_json("api", f"repos/{REPO}/issues/{PR}/comments?per_page=100")
    for c in comments:
        if c["user"]["login"] == BOT and marker in c["body"]:
            if c["body"] != body:
                run("gh", "api", "-X", "PATCH", f"repos/{REPO}/issues/comments/{c['id']}", "-f", f"body={body}")
            return
    run("gh", "api", f"repos/{REPO}/issues/{PR}/comments", "-f", f"body={body}")


def main():
    pr = gh_json("pr", "view", PR, "--repo", REPO, "--json",
                 "author,body,headRefName,baseRefName,files,commits,reviews")
    author = pr["author"]["login"]
    body = pr["body"] or ""
    files = [f["path"] for f in pr["files"]]

    problems = []
    if pr["baseRefName"] != "main":
        problems.append("PRs go into `main`.")
    if not re.fullmatch(r"\d+-[a-z0-9][a-z0-9-]*", pr["headRefName"]):
        problems.append(f"Branch `{pr['headRefName']}` should be named `<issue#>-<short-slug>`, "
                        "e.g. `14-phone-normalizer`.")
    if not re.search(r"(?i)\b(closes|fixes|resolves) #\d+", body):
        problems.append("The description needs `Closes #N` for the issue this PR finishes.")
    texts = [body] + [f"{c.get('messageHeadline', '')}\n{c.get('messageBody', '')}" for c in pr["commits"]]
    if any(re.search(r"(?im)^co-authored-by:|generated with \[", t) for t in texts):
        problems.append("Remove tool-attribution footers and co-author trailers from the description "
                        "and the commit messages (AGENTS.md section 5).")

    rules = codeowners()
    needs = set()
    hold = False
    for path in files:
        if path.startswith(".github/"):
            hold = True
        owners = owners_for(path, rules)
        if not owners:
            continue
        if path.startswith("contracts/") or path.startswith("eval/"):
            needs.update(o for o in owners if o.lower() != author.lower())
        elif owners[0].lower() != author.lower():
            needs.add(owners[0])

    latest = {}
    for r in pr["reviews"]:
        if r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[r["author"]["login"].lower()] = r["state"]
    waiting = sorted(n for n in needs if latest.get(n.lower()) != "APPROVED")

    if problems:
        decision = "fail"
        note = "This PR breaks a team rule, so it won't merge yet:\n\n" + "\n".join(f"- {p}" for p in problems)
    elif hold:
        decision = "hold"
        note = "Checks passed. This PR changes `.github/`, so the lead merges it by hand."
    elif waiting:
        decision = "review"
        note = ("Checks passed. This PR touches files owned by someone else, so it merges on its own "
                "once they approve: " + ", ".join(f"@{w}" for w in waiting))
        try:
            run("gh", "pr", "edit", PR, "--repo", REPO, "--add-reviewer", ",".join(waiting))
        except subprocess.CalledProcessError as e:
            print(f"Could not request reviewers: {e.stderr.strip()}")
    else:
        decision = "merge"
        note = "Checks passed and you own every file here, so this merges on its own once the tests pass."

    print(f"decision={decision}\n{note}")
    upsert_comment(f"{MARKER}\n{note}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        out.write(f"decision={decision}\n")
    return 1 if decision == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
