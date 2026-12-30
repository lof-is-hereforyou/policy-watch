#!/usr/bin/env python3
"""Rebuilds model/weights.json and config/cited.json from the two public systems reports.

Run by hand only when the reports or the section tags change (needs PyYAML):
    python3 tools/train.py --crosswalk domain-crosswalk.yaml --reports ../alabama-mental-health-systems ../north-alabama-mental-health-systems
"""
import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from watch import sorter  # noqa: E402

BILL = re.compile(r"\b(HB|SB|HJR|SJR)\s?(\d+)\b")
ACT = re.compile(r"\bAct\s(?:No\.\s?)?(\d{4}-\d+)\b")
CODE = re.compile(r"(?<![\d-])(\d{1,2}[A-Z]?-\d{1,3}[A-Z]?-\d{1,4}(?:\.\d+)?)(?![\d-])")
YEAR = re.compile(r"\b(20\d\d)\b(?=[^.]{0,20}(?:Regular|Special) Session)")


def load(reports, crosswalk):
    cw = yaml.safe_load(Path(crosswalk).read_text())
    rows, cited = [], []
    for rep in reports:
        rep = Path(rep)
        key = "north-alabama" if "north" in rep.name else "alabama"
        tags = cw["sections"][key]
        for r in yaml.safe_load((rep / "content-pack" / "references.yaml").read_text()):
            secs = r.get("cited_in") or []
            count = Counter(d for s in secs for d in (tags.get(s, {}).get("domains") or []))
            text = r["title"] + " " + (r.get("summary") or "")
            if count:
                top = max(count.values())
                rows.append((key, r["title"], text, {d for d, c in count.items() if c >= top / 2}, set(count)))
            blob = " ".join([r["title"], r.get("citation") or ""])
            y = YEAR.search(blob) or re.search(r"\bAct (20\d\d)-", blob)
            entry = {
                "report": key, "ref": r["n"], "title": r["title"], "url": r.get("url"), "sections": secs,
                "bills": sorted({f"{y.group(1)}:{a}{int(b)}" for a, b in BILL.findall(blob)}) if y else [],
                "acts": sorted(set(ACT.findall(blob))),
                "code": sorted(set(CODE.findall(blob))) if re.search(r"Code of Alabama|§", blob) else [],
            }
            cited.append(entry)
    return rows, cited


def fit(rows, min_df=3):
    docs = [Counter(sorter.tokens(x[2])) for x in rows]
    df = Counter(w for d in docs for w in d)
    n = len(rows)
    idf = {w: math.log(n / c) for w, c in df.items() if min_df <= c < n * 0.5}
    cent = {}
    for d in sorter.IDS:
        c = Counter()
        for x in rows:
            if d in x[3]:
                for w, a in sorter.vector(x[2], idf).items():
                    c[w] += a / len(x[3])
        z = math.sqrt(sum(a * a for a in c.values())) or 1.0
        cent[d] = {w: round(a / z, 4) for w, a in c.most_common(600)}
    return {"idf": {w: round(a, 3) for w, a in idf.items()}, "centroids": cent}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--crosswalk", required=True)
    ap.add_argument("--reports", nargs="+", required=True)
    a = ap.parse_args()
    rows, cited = load(a.reports, a.crosswalk)
    for i, name in ((1, "title only"), (2, "title and summary")):
        hit = two = 0
        for k in range(10):
            m = fit([x for j, x in enumerate(rows) if j % 10 != k])
            for x in rows[k::10]:
                s = sorter.score(x[i], m)
                o = sorted(sorter.IDS, key=lambda d: -s[d])
                hit += o[0] in x[4]
                two += bool(set(o[:2]) & x[4])
        base = Counter(d for x in rows for d in x[4]).most_common(1)[0]
        print(f"{name}: first choice right {hit/len(rows):.0%}, one of first two right {two/len(rows):.0%} "
              f"(always guessing {base[0]}: {base[1]/len(rows):.0%}; {len(rows)} sources, 10-fold)")
    m = fit(rows)
    (ROOT / "model" / "weights.json").write_text(json.dumps(m, separators=(",", ":"), sort_keys=True))
    keep = [c for c in cited if c["url"] or c["bills"] or c["acts"] or c["code"]]
    (ROOT / "config" / "cited.json").write_text(json.dumps(keep, indent=1, ensure_ascii=False))
    print("cited:", len(keep), "with bills", sum(bool(c["bills"]) for c in keep), "with code sections", sum(bool(c["code"]) for c in keep))


if __name__ == "__main__":
    main()
