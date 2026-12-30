"""Sorts an item into the eight domains with word statistics learned from the sources the two
systems reports cite, plus a few plain word rules. The learned weights are in model/weights.json;
tools/train.py rebuilds them. No AI model is used."""
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOMAINS = json.loads((ROOT / "config" / "domains.json").read_text())["domains"]
IDS = [d["id"] for d in DOMAINS]

RULES = {
    "policy-and-governance": r"commitment|code of alabama|\bboards?\b|commission\b|task force|consent|regulat|statut|confidential|oversight|certif",
    "financing-and-coverage": r"medicaid|medicare|insur|appropriat|\bfund(?:s|ing|ed)?\b|budget|grants?\b|payment|reimburs|coverage|parity|claims?\b|benefit",
    "workforce": r"workforce|licens|counselor|therapist|social work|psychologist|nurse|staffing|wage|loan repayment|training|compact|peer specialist",
    "data-evaluation-and-quality": r"\bdata\b|survey|report(?:ing)?\b|quality|measure|evaluat|audit|dashboard|monitor|standards",
    "prevention-and-early-intervention": r"prevent|early intervention|screening|school-based|awareness|first[ -]episode|early psychosis|red ribbon|head start|home visit",
    "access-and-service-delivery": r"telehealth|clinic|outpatient|community mental health|treatment|access|service delivery|integrated care|waiting|rural",
    "crisis-and-acute-care": r"crisis|\b988\b|suicid|inpatient|hospital|emergency|commitment|overdose|naloxone|stabiliz|psychiatric bed",
    "community-supports-and-recovery": r"recovery|peer support|housing|supported employment|rehabilitat|boarding home|residential|day program|caregiver",
}
RULES = {k: re.compile(v, re.I) for k, v in RULES.items()}
# Phrases that settle the question by themselves.
STRONG = {
    "data-evaluation-and-quality": r"data collection",
    "prevention-and-early-intervention": r"\bprevent(?:ion|ing)\b|stigma|early psychosis",
    "financing-and-coverage": r"block grant|appropriations? (?:for|from|bill)|state directed payment|essential health benefit",
    "workforce": r"counseling compact|loan repayment|workforce|officer wellness",
    "access-and-service-delivery": r"telehealth|telemedicine",
    "crisis-and-acute-care": r"\b988\b|crisis (?:center|care|system|line)|overdose|suicide",
}
STRONG = {k: re.compile(v, re.I) for k, v in STRONG.items()}
STOP = set("the and for with that from this are was were has have its not but their which who into under other than such any all may shall"
           " will been about also they them these those one two new per more alabama state states health mental act bill section sections".split())


def tokens(text):
    out = []
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def vector(text, idf):
    v = {w: (1 + math.log(c)) * idf[w] for w, c in Counter(tokens(text)).items() if w in idf}
    z = math.sqrt(sum(a * a for a in v.values())) or 1.0
    return {w: a / z for w, a in v.items()}


def score(text, model, rule_weight=0.10):
    v = vector(text, model["idf"])
    out = {}
    for d in IDS:
        c = model["centroids"][d]
        s = sum(a * c.get(w, 0.0) for w, a in v.items())
        out[d] = s + rule_weight * min(2, len(set(m.lower() for m in RULES[d].findall(text or ""))))
        if d in STRONG and STRONG[d].search(text or ""):
            out[d] += 0.25
    return out


def load():
    return json.loads((ROOT / "model" / "weights.json").read_text())


def sort_item(text, model, floor=0.10, near=0.85):
    """At most two domains, best first. Too little to go on: none, and the page says 'not sorted yet'."""
    s = score(text, model)
    order = sorted(IDS, key=lambda d: -s[d])
    if s[order[0]] < floor:
        return []
    out = [order[0]]
    if s[order[1]] >= near * s[order[0]]:
        out.append(order[1])
    return out
