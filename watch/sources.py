"""One function per source. Each returns a list of items, or raises. Parsing is kept apart from
fetching so the tests can run on saved samples."""
import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime

from . import words

AGENT = "policy-watch (public policy list; github.com/lof-is-hereforyou/policy-watch)"
MAX_BYTES = 30_000_000


class SourceError(Exception):
    """Message is safe to publish: never holds a web address, because addresses can hold a key."""


def get(url, params=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json, application/rss+xml, */*;q=0.5"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        raise SourceError(f"The source answered with error {e.code}.") from None
    except Exception as e:  # noqa: BLE001 - any network failure means the same thing here
        raise SourceError(f"The source could not be reached ({type(e).__name__}).") from None
    if len(body) > MAX_BYTES:
        raise SourceError("The answer was larger than expected.")
    return body


def get_json(url, params=None):
    try:
        return json.loads(get(url, params))
    except ValueError:
        raise SourceError("The answer was not readable.") from None


def clean(s, limit=400):
    s = html.unescape(re.sub(r"<[^>]*>", " ", str(s or "")))
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def official(url, *hosts):
    """Only https links on the source's own site are published."""
    u = urllib.parse.urlsplit(str(url or "").strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in hosts):
        return None
    return u.geturl()


def item(**k):
    """`text` is used for sorting and matching only and is dropped before publishing."""
    return {**{"status": None, "text": ""}, **k}


# ------------------------------------------------------------------ Alabama Legislature, via LegiScan

BILL_STATUS = {0: "Prefiled", 1: "Introduced", 2: "Passed first chamber", 3: "Passed both chambers", 4: "Passed", 5: "Vetoed", 6: "Did not pass"}


def parse_legiscan(doc, today):
    if doc.get("status") != "OK":
        raise SourceError("LegiScan refused the request. The key may be wrong or over its monthly limit.")
    ml = dict(doc["masterlist"])
    session = ml.pop("session", {})
    over = bool(session.get("sine_die")) or int(session.get("year_end") or today.year) < today.year
    out = []
    for b in ml.values():
        title, desc = clean(b.get("title")), clean(b.get("description"), 2000)
        text = f"{title} {desc}"
        if not (words.is_core(text) or words.is_coverage(text) or words.is_state_budget(text)):
            continue
        num = str(b.get("number") or "")
        code = int(b.get("status") or 0)
        resolution = "R" in re.sub(r"\d", "", num)[1:]
        if over and code != 4:
            continue  # the session has ended; only what passed still matters
        status = BILL_STATUS.get(code, "Introduced")
        if code == 4:
            status = "Adopted" if resolution else "Enacted"
        url = official(b.get("url"), "legiscan.com")
        when = b.get("last_action_date") or b.get("status_date")
        if not url or not when or when.startswith("0000"):
            continue
        out.append(item(
            id=f"al-bill-{int(b['bill_id'])}", title=f"{num}: {title}", source="Alabama Legislature, via LegiScan", source_url=url,
            date=when, type="bill", jurisdiction="Alabama", status=status, last_action=clean(b.get("last_action"), 200) or None,
            text=text, bill_key=f"{session.get('year_start') or when[:4]}:{num}", law=code == 4))
    return out


CODE = re.compile(r"(?<![\d-])(\d{1,2}[A-Z]?-\d{1,3}[A-Z]?-\d{1,4}(?:\.\d+)?)(?![\d-])")


def new_laws(doc):
    """Every enacted Alabama bill whose title or description names a Code of Alabama section, on any subject.
    The coalition website compares these with the laws on its own list."""
    out = []
    for b in (doc.get("masterlist") or {}).values():
        num = str(b.get("number") or "")
        if int(b.get("status") or 0) != 4 or "R" in re.sub(r"\d", "", num)[1:]:
            continue
        code = sorted(set(CODE.findall(f"{b.get('title') or ''} {b.get('description') or ''}")))
        url = official(b.get("url"), "legiscan.com")
        if code and url:
            out.append({"id": f"al-bill-{int(b['bill_id'])}", "title": f"{num}: {clean(b.get('title'), 200)}", "source_url": url,
                        "date": b.get("last_action_date") or b.get("status_date"), "code": code})
    return out


def session_read(doc):
    """Which session LegiScan sent and how many bills, so an empty result can be explained."""
    ml = doc.get("masterlist") or {}
    ses = ml.get("session") or {}
    return f"{clean(ses.get('session_name')) or 'Unnamed session'} ({ses.get('year_start')}): {len(ml) - ('session' in ml)} bills read"


def legiscan(ctx):
    doc = get_json("https://api.legiscan.com/", {"key": ctx["key"], "op": "getMasterList", "state": "AL"})
    found = parse_legiscan(doc, ctx["today"])
    ctx["read"], ctx["laws"] = session_read(doc), new_laws(doc)
    return found


# ------------------------------------------------------------------ Congress

KINDS = {"HR": ("H.R.", "house-bill"), "S": ("S.", "senate-bill"), "HJRES": ("H.J.Res.", "house-joint-resolution"), "SJRES": ("S.J.Res.", "senate-joint-resolution"),
         "HCONRES": ("H.Con.Res.", "house-concurrent-resolution"), "SCONRES": ("S.Con.Res.", "senate-concurrent-resolution"),
         "HRES": ("H.Res.", "house-resolution"), "SRES": ("S.Res.", "senate-resolution")}


def congress_number(day):
    """A Congress begins on January 3 of each odd year; the 119th began in 2025."""
    y = day.year - (1 if (day.month, day.day) < (1, 3) else 0)
    return (y - 1789) // 2 + 1


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def federal_status(action):
    a = action.lower()
    if "became public law" in a:
        return "Enacted"
    if "vetoed" in a:
        return "Vetoed"
    if "presented to president" in a:
        return "Sent to the President"
    if re.search(r"(passed|agreed to in) (?:the )?(?:house|senate)|received in the (?:house|senate)", a):
        return "Passed one chamber"
    if "referred to" in a or "committee" in a:
        return "In committee"
    return "Active"


def parse_congress(doc):
    out = []
    for b in doc.get("bills", []):
        title = clean(b.get("title"))
        kind = KINDS.get(str(b.get("type", "")).upper())
        act = b.get("latestAction") or {}
        if not kind or not words.is_core(title) or not act.get("actionDate"):
            continue
        n, c = int(b["number"]), int(b["congress"])
        status = federal_status(act.get("text") or "")
        out.append(item(
            id=f"us-bill-{c}-{b['type'].lower()}{n}", title=f"{kind[0]} {n}: {title}", source="Congress.gov",
            source_url=f"https://www.congress.gov/bill/{ordinal(c)}-congress/{kind[1]}/{n}", date=act["actionDate"], type="bill",
            jurisdiction="Federal", status=status, last_action=clean(act.get("text"), 200), text=title, law=status == "Enacted"))
    return out


def congress(ctx):
    out, base = [], f"https://api.congress.gov/v3/bill/{congress_number(ctx['today'])}"
    for page in range(40):
        doc = get_json(base, {"api_key": ctx["key"], "format": "json", "limit": 250, "offset": page * 250,
                              "sort": "updateDate desc", "fromDateTime": f"{ctx['since']}T00:00:00Z"})
        out += parse_congress(doc)
        if len(doc.get("bills", [])) < 250:
            return out
    raise SourceError("More bills changed than one run can read.")


# ------------------------------------------------------------------ Federal Register

FR_TERMS = ['"mental health"', '"behavioral health"', '"substance use"']
FR_FIELDS = ["title", "type", "abstract", "document_number", "html_url", "publication_date", "comments_close_on", "action"]


def parse_register(doc):
    out = []
    for r in doc.get("results") or []:
        title, abstract = clean(r.get("title"), 600), clean(r.get("abstract"), 3000)
        text, kind = f"{title} {abstract}", r.get("type")
        core, routine = words.is_core(text), bool(words.ROUTINE.search(title))
        if kind in ("Rule", "Proposed Rule"):
            keep, typ, status = core or words.is_coverage(title), "rule", "Final rule" if kind == "Rule" else "Proposed rule"
        elif kind == "Notice":
            money = bool(re.search(r"funding opportunit|grant (?:program|guideline)|availability of funds", text, re.I))
            keep = (core and not routine) or bool(re.search(r"mental health.{0,60}block grant", title, re.I))
            typ, status = ("funding notice" if money else "notice"), "Notice"
        else:
            continue
        url = official(r.get("html_url"), "federalregister.gov")
        if keep and url:
            close = r.get("comments_close_on")
            out.append(item(id=f"fr-{r['document_number']}", title=title, source="Federal Register", source_url=url, date=r["publication_date"],
                            type=typ, jurisdiction="Federal", status=status, comments_close=close or None, text=text))
    return out


def register(ctx):
    seen = {}
    for term in FR_TERMS:
        for page in range(1, 6):
            doc = get_json("https://www.federalregister.gov/api/v1/documents.json", {
                "per_page": 100, "page": page, "order": "newest", "conditions[term]": term, "conditions[type][]": ["RULE", "PRORULE", "NOTICE"],
                "conditions[publication_date][gte]": ctx["since"], "fields[]": FR_FIELDS})
            seen.update({i["id"]: i for i in parse_register(doc)})
            if page >= int(doc.get("total_pages") or 1):
                break
    return list(seen.values())


# ------------------------------------------------------------------ RSS sources

def rss(body):
    if re.search(rb"<!(?:DOCTYPE|ENTITY)", body[:5000], re.I):
        raise SourceError("The feed was not in the expected form.")
    try:
        root = ET.fromstring(body.strip())
    except ET.ParseError:
        raise SourceError("The feed was not readable.") from None
    entries = root.findall("./channel/item")
    if not entries:
        raise SourceError("The feed was empty.")
    for e in entries:
        try:
            when = parsedate_to_datetime(e.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            continue
        yield {"title": clean(e.findtext("title")), "link": e.findtext("link"), "date": when,
               "tags": [clean(c.text) for c in e.findall("category")], "about": clean(e.findtext("description"), 600)}


def slug(url):
    return re.sub(r"[^a-z0-9]+", "-", urllib.parse.urlsplit(url).path.lower()).strip("-")[:100]


def parse_admh(body):
    out = []
    for e in rss(body):
        url = official(e["link"], "mh.alabama.gov")
        tags, title = set(e["tags"]), e["title"]
        if not url or not tags & {"Memos", "Press Release"}:
            continue
        m = re.fullmatch(r"\d{2}-([A-Z]+)-\d+", title)
        if m:
            if m.group(1) == "DD":
                continue  # developmental disabilities division: outside this list's subject
            about = re.sub(r"\s*(?:Download)?\s*" + re.escape(title) + r".*$", "", e["about"], flags=re.S).strip(" |-–")
            title = f"Memo {title}: {clean(about, 200)}" if about else f"Memo {title}"
        out.append(item(id=f"admh-{slug(url)}", title=title, source="Alabama Department of Mental Health", source_url=url, date=e["date"],
                        type="notice", jurisdiction="Alabama", status="Provider memo" if m else "Press release", text=f"{title} {e['about']}"))
    return out


def admh(_ctx):
    return parse_admh(get("https://mh.alabama.gov/feed/"))


def parse_reflector(body):
    out = []
    for e in rss(body):
        url = official(e["link"], "alabamareflector.com")
        text = " ".join([e["title"], *e["tags"], e["about"]])
        if not url or re.search(r"commentary|opinion|column", " ".join([url, *e["tags"]]), re.I):
            continue
        # The headline itself has to be about mental health or Medicaid; a passing mention is not enough.
        if words.HARM.search(e["title"]) or not (words.is_core(e["title"]) or words.is_coverage(e["title"])):
            continue
        out.append(item(id=f"news-{slug(url)}", title=e["title"], source="Alabama Reflector", source_url=url, date=e["date"], type="news",
                        jurisdiction="Alabama", status="News report", text=text))
    return out


def reflector(_ctx):
    return parse_reflector(get("https://alabamareflector.com/feed/"))


SOURCES = [
    {"id": "legiscan-al", "name": "Alabama Legislature, via LegiScan", "home": "https://legiscan.com/AL", "run": legiscan, "key": "LEGISCAN_KEY", "every_hours": 20,
     "credit": "Alabama bill data from LegiScan, CC BY 4.0"},
    {"id": "congress", "name": "Congress.gov", "home": "https://www.congress.gov/", "run": congress, "key": "CONGRESS_KEY", "first_days": 30},
    {"id": "federal-register", "name": "Federal Register", "home": "https://www.federalregister.gov/", "run": register, "first_days": 180},
    {"id": "admh", "name": "Alabama Department of Mental Health", "home": "https://mh.alabama.gov/", "run": admh},
    {"id": "alabama-reflector", "name": "Alabama Reflector", "home": "https://alabamareflector.com/", "run": reflector},
]


def since(src, state, today):
    last = state.get(src["id"], {}).get("last_ok")
    return (date.fromisoformat(last[:10]) - timedelta(days=3) if last else today - timedelta(days=src.get("first_days", 30))).isoformat()


def too_soon(src, state, now, by_hand=False):
    """LegiScan allows this list to be fetched once an hour at most. We ask once a day; a run started
    by hand may ask again after an hour. Failed tries count too."""
    tried = state.get(src["id"], {}).get("last_try")
    if not src.get("every_hours") or not tried:
        return False
    wait = 1.1 if by_hand else src["every_hours"]
    return datetime.fromisoformat(now) - datetime.fromisoformat(tried) < timedelta(hours=wait)
