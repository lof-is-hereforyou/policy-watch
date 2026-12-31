#!/usr/bin/env python3
"""The daily run: ask each source, sort what is new, write the public files.

    python3 -m watch.run            ask the sources, then build public/
    python3 -m watch.run --build    only rebuild public/ from data/
"""
import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

from . import sorter, sources, words

ROOT = Path(__file__).resolve().parent.parent
HOME = "https://lof-is-hereforyou.github.io/policy-watch/"
KEEP_DAYS = {"news": 180, "notice": 365}
ORDER = ["id", "title", "source", "source_url", "date", "type", "jurisdiction", "domain_ids", "system_ids", "status", "last_action", "comments_close", "first_seen"]
CODE = sources.CODE


def read(path, default):
    p = ROOT / path
    return json.loads(p.read_text()) if p.exists() else default


def write(path, data):
    p = ROOT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def matches(it, cited):
    """Reference entries in the systems reports that this item may have changed. A bill counts only once it is law."""
    text = it.get("text", "")
    codes = set(CODE.findall(text)) if it.get("law") and it["jurisdiction"] == "Alabama" else set()
    out = []
    for c in cited:
        same_url = bool(c["url"]) and c["url"].rstrip("/") == it["source_url"].rstrip("/")
        same_bill = bool(it.get("law")) and it.get("bill_key") in c["bills"]
        if same_url or same_bill or codes & set(c["code"]):
            out.append(c)
    return out


def merge(items, found, model, fixes, cited, today):
    """Adds or updates items. Returns the recheck notes for people to follow up."""
    notes = []
    for raw in found:
        fix = fixes.get(raw["id"], {})
        if fix.get("hide"):
            items.pop(raw["id"], None)
            continue
        old = items.get(raw["id"])
        new = {k: raw[k] for k in ORDER if raw.get(k) is not None}
        new["domain_ids"] = sorter.sort_item(raw["text"], model)
        new["system_ids"] = words.systems(raw["text"] if raw["type"] == "bill" else raw["title"])
        new["first_seen"] = old["first_seen"] if old else today.isoformat()
        changed = not old or old.get("status") != new.get("status")
        hit = matches(raw, cited) if changed else []
        if hit:
            notes.append({"id": raw["id"], "status": raw["status"], "title": raw["title"], "url": raw["source_url"],
                          "refs": [{k: c[k] for k in ("report", "ref", "title", "sections")} for c in hit]})
        items[raw["id"]] = new
    return notes


def tidy(items, fixes, today):
    now = sources.congress_number(today)
    for i in list(items):
        it = items[i]
        fix = fixes.get(i, {})
        if fix.get("hide") or it["date"] < (today - timedelta(days=KEEP_DAYS.get(it["type"], 730))).isoformat():
            del items[i]
            continue
        for k in ("domain_ids", "system_ids"):
            if k in fix:
                it[k] = fix[k]
        m = re.match(r"us-bill-(\d+)-", i)
        if m and int(m.group(1)) < now and it["status"] not in ("Enacted", "Vetoed"):
            it["status"] = f"Ended with the {sources.ordinal(int(m.group(1)))} Congress"
    return items


def collect(today, now, env=os.environ):
    items = {i["id"]: i for i in read("data/items.json", [])}
    state = read("data/state.json", {})
    fixes = {k: v for k, v in read("config/corrections.json", {}).items() if not k.startswith("_")}
    model, cited, notes = sorter.load(), read("config/cited.json", []), []
    for s in sources.SOURCES:
        st = state.setdefault(s["id"], {})
        key = (env.get(s["key"]) or "").strip() if s.get("key") else None
        if s.get("key") and not key:
            st.update(ok=None, note="Waiting for a free access key.")
            print(f"{s['id']}: no key yet, skipped")
            continue
        if sources.too_soon(s, state, now, env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"):
            print(f"{s['id']}: asked recently, skipped")
            continue
        if s.get("every_hours"):
            st["last_try"] = now
        ctx = {"key": key, "today": today, "since": sources.since(s, state, today)}
        try:
            found = s["run"](ctx)
        except sources.SourceError as e:
            st.update(ok=False, note=str(e), fails=st.get("fails", 0) + 1)
        except Exception as e:  # noqa: BLE001 - one broken source must not stop the others
            st.update(ok=False, note=f"The answer was not in the expected form ({type(e).__name__}).", fails=st.get("fails", 0) + 1)
        else:
            notes += merge(items, found, model, fixes, cited, today)
            st.update(ok=True, note=None, last_ok=now, fails=0)
            if ctx.get("laws"):
                laws = {x["id"]: x for x in read("data/laws.json", []) + ctx["laws"] if (x["date"] or "") >= (today - timedelta(days=730)).isoformat()}
                write("data/laws.json", sorted(laws.values(), key=lambda x: (x["date"], x["id"]), reverse=True))
            if ctx.get("read"):
                st["read"] = ctx["read"]
                print(f"{s['id']}: {ctx['read']}")
            print(f"{s['id']}: {len(found)} relevant items")
            continue
        print(f"{s['id']}: FAILED. {st['note']}")
    tidy(items, fixes, today)
    ranked = sorted(items.values(), key=lambda i: (i["date"], i["id"]), reverse=True)
    write("data/items.json", ranked)
    write("data/state.json", state)
    write("data/notes.json", {"recheck": notes, "failing": [
        {"id": s["id"], "name": s["name"], "note": state[s["id"]]["note"], "days": state[s["id"]]["fails"]}
        for s in sources.SOURCES if state[s["id"]].get("fails", 0) == 3]})
    return any(state[s["id"]].get("ok") for s in sources.SOURCES)


def feed(now):
    state, cfg = read("data/state.json", {}), read("config/domains.json", {})
    srcs = [{"id": s["id"], "name": s["name"], "home": s["home"], "ok": state.get(s["id"], {}).get("ok"),
             "last_checked": state.get(s["id"], {}).get("last_ok"), "note": state.get(s["id"], {}).get("note"), "credit": s.get("credit")} for s in sources.SOURCES]
    checked = max((x["last_checked"] for x in srcs if x["last_checked"]), default=None)
    return {"version": 1, "title": "Mental health policy watch", "home": HOME, "checked_at": checked, "built_at": now,
            "about": "Listed automatically by word rules from official sources and one news outlet. Being listed is not support or opposition.",
            "domains": cfg["domains"], "connected_systems": cfg["connected_systems"], "sources": srcs, "items": read("data/items.json", []),
            "laws": read("data/laws.json", [])}


def rss(f, limit=60):
    r = ET.Element("rss", version="2.0")
    ch = ET.SubElement(r, "channel")
    names = {d["id"]: d["label"] for d in f["domains"]}
    for k, v in (("title", f["title"]), ("link", HOME), ("description", f["about"]), ("language", "en-us")):
        ET.SubElement(ch, k).text = v
    if f["checked_at"]:
        ET.SubElement(ch, "lastBuildDate").text = format_datetime(datetime.fromisoformat(f["checked_at"]))
    for i in sorted(f["items"], key=lambda i: (i["first_seen"], i["date"]), reverse=True)[:limit]:
        e = ET.SubElement(ch, "item")
        ET.SubElement(e, "title").text = i["title"]
        ET.SubElement(e, "link").text = i["source_url"]
        ET.SubElement(e, "guid", isPermaLink="false").text = f"{i['id']}:{i.get('status') or ''}"
        ET.SubElement(e, "pubDate").text = format_datetime(datetime.fromisoformat(i["date"]).replace(tzinfo=timezone.utc))
        ET.SubElement(e, "description").text = " · ".join(x for x in (i["source"], i.get("status")) if x)
        for d in i["domain_ids"]:
            ET.SubElement(e, "category").text = names[d]
    return b'<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(r, encoding="utf-8")


def build(now):
    out = ROOT / "public"
    out.mkdir(exist_ok=True)
    f = feed(now)
    (out / "policy-feed.json").write_text(json.dumps(f, ensure_ascii=False, separators=(",", ":")))
    (out / "feed.xml").write_bytes(rss(f))
    (out / ".nojekyll").write_text("")
    for p in (ROOT / "site").iterdir():
        (out / p.name).write_bytes(p.read_bytes())
    print(f"public/: {len(f['items'])} items")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    a = ap.parse_args()
    now = datetime.now(timezone.utc).replace(microsecond=0)
    ok = True if a.build else collect(now.date(), now.isoformat())
    build(now.isoformat())
    if not ok:
        print("No source answered.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
