"""Which items belong in the feed, decided by plain word rules. No AI."""
import re

# Any of these in a title or official description makes an item relevant.
CORE = re.compile(
    r"mental(?:ly)?[ -](?:health|ill|illness|hygiene)|behavioral[ -]health|psychiatr|psycholog(?:ist|ical)|"
    r"suicid|\b988\b|crisis (?:care|center|line|response|stabiliz|service)|"
    r"(?:civil|involuntary|outpatient) commitment|substance[ -](?:use|abuse|misuse)|"
    r"addiction|overdose|opioid|naloxone|recovery (?:residence|support|housing)|"
    r"(?:licensed|professional|school|marriage and family) (?:counselor|therapist)|counseling compact|"
    r"peer (?:support|specialist)|trauma[ -]informed|social work(?:er)?s?\b|drug court|"
    r"early psychosis|first[ -]episode|community mental|serious emotional disturbance", re.I)

# Money and coverage words that count only where a source is already about Alabama or health.
COVERAGE = re.compile(r"\bmedicaid\b|essential health benefit|block grants?\b", re.I)
STATE_BUDGET = re.compile(r"(?:general fund|education trust fund)\b.{0,80}appropriat|appropriat.{0,80}(?:general fund|education trust fund)", re.I)

# Routine federal paperwork.
ROUTINE = re.compile(r"information collection|notice of closed meeting|sunshine act|privacy act of 1974|agency forms|"
                     r"proposed data collection|office of management and budget|notices? of (?:\w+ )?meetings?\b|scientific merit review|"
                     r"nominations? for|advisory (?:committee|council|board)|summary of advances", re.I)

# News headlines about a person's death or an act of violence are not policy items, and automatic
# reposting could do harm. They never enter the feed.
HARM = re.compile(r"suicide[sd]?\b(?!.{0,30}(?:prevent|hotline|lifeline|crisis line|988|policy|bill|law))|"
                  r"\b(?:dies?|died|dead|deaths?|killed|killing|murder\w*|shoot\w*|shot|stabb\w*|rape\w*|assault\w*|execution|executed)\b", re.I)

SYSTEMS = {
    "children-and-schools": r"\b(?:child(?:ren)?|youth|minors?|juvenile|school|student|foster|child welfare|adolescent|pediatric|education|head start|parent(?:al|s)?)\b",
    "courts-police-and-jails": r"\b(?:courts?|jails?|prisons?|sheriff|police|law enforcement|probate|inmates?|corrections?|criminal|justice|incarcerat\w*|parole|probation|reentry)\b",
    "housing-and-social-conditions": r"\b(?:housing|homeless\w*|evict\w*|transportation|public transit|food (?:assistance|stamps|insecurity)|nutrition assistance|unemploy\w*|broadband|boarding homes?)\b",
    "physical-health-care": r"\b(?:primary care|physical health|hospitals?|rural health|health centers?|emergency departments?|integrated care|collaborative care|maternal|chronic (?:disease|pain|condition)s?)\b",
    "family-friends-and-community": r"(?<!marriage and )\b(?:famil(?:y|ies)|caregivers?|kinship|faith[ -]based|church(?:es)?|community organizations?)\b",
}
SYSTEMS = {k: re.compile(v, re.I) for k, v in SYSTEMS.items()}


def is_core(text):
    return bool(CORE.search(text or ""))


def is_coverage(text):
    return bool(COVERAGE.search(text or ""))


def is_state_budget(text):
    return bool(STATE_BUDGET.search(text or ""))


def systems(text):
    return [k for k, rx in SYSTEMS.items() if rx.search(text or "")]
