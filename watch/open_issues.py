#!/usr/bin/env python3
"""Opens GitHub issues from data/notes.json: passages to recheck, and sources that stopped answering.
Uses the gh command, which GitHub's own runners include. Never opens the same issue twice."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def drafts(notes):
    for n in notes["recheck"]:
        lines = [f"[{n['title']}]({n['url']}) is now listed as: {n['status']}.", "",
                 "The systems reports cite something it may change. Please check these passages:", ""]
        for r in n["refs"]:
            lines.append(f"- {'North Alabama' if r['report'] == 'north-alabama' else 'Statewide'} report, reference {r['ref']}: {r['title']}. "
                         f"Cited in: {', '.join(r['sections']) or 'not cited in the text'}.")
        lines += ["", "Matched by bill number, web address or Code of Alabama section. A match does not mean the report is wrong."]
        yield f"Recheck the reports: {n['title'][:120]} ({n['status']})", "\n".join(lines)
    for s in notes["failing"]:
        yield f"{s['name']} has not answered for {s['days']} runs", f"{s['note']}\n\nOlder items stay listed. The page shows when this source was last checked."


def main():
    todo = list(drafts(json.loads((ROOT / "data" / "notes.json").read_text())))
    if not todo:
        return
    have = {i["title"] for i in json.loads(subprocess.run(
        ["gh", "issue", "list", "--state", "open", "--limit", "500", "--json", "title"], check=True, capture_output=True, text=True).stdout)}
    for title, body in todo:
        if title not in have:
            subprocess.run(["gh", "issue", "create", "--title", title, "--body", body], check=True)


if __name__ == "__main__":
    main()
