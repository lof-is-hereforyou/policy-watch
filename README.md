# policy-watch

A public list of what is changing in mental health policy that affects Alabama: bills, federal rules, state
notices and news reports. It checks its sources once a day, sorts each item into eight domains, and publishes
the result as a data file and an RSS feed that any web page can use.

- List: https://lof-is-hereforyou.github.io/policy-watch/
- Data: https://lof-is-hereforyou.github.io/policy-watch/policy-feed.json
- RSS: https://lof-is-hereforyou.github.io/policy-watch/feed.xml

It uses word rules and word statistics, not AI. It publishes a title, source, date, status, domain and link,
and never a summary, an opinion or a position. **Being listed is not support or opposition.**

## Sources

| Source | What is taken | Key |
|---|---|---|
| Alabama Legislature, via [LegiScan](https://legiscan.com/legiscan) (CC BY 4.0, credit required) | Bills whose title or description mentions mental health, Medicaid or the two state budgets | `LEGISCAN_KEY` |
| [Congress.gov](https://api.congress.gov/) | Bills whose title mentions mental health | `CONGRESS_KEY` |
| [Federal Register](https://www.federalregister.gov/developers) | Rules and notices; routine paperwork notices are left out | none |
| [Alabama Department of Mental Health](https://mh.alabama.gov/) | Memos and press releases; developmental disabilities memos are left out | none |
| [Alabama Reflector](https://alabamareflector.com/) | Headlines about mental health or Medicaid, with a link. No opinion pieces, and no headlines about a death or an act of violence | none |

LegiScan is asked once a day, or at most once an hour when a run is started by hand.

Keys are free. Add them under Settings → Secrets and variables → Actions. A source with no key is skipped and
the list says so. If a source fails, its older items stay and the page shows when it last answered.

## Set up

1. Settings → Pages → Source: **GitHub Actions**.
2. Add the two keys (above).
3. Actions → **Daily policy check** → Run workflow. After that it runs every morning.

## Fix a mistake

Edit `config/corrections.json`. Use the item's id from the data file:

```json
{
 "fr-2026-12345": { "domain_ids": ["workforce"] },
 "al-bill-1234567": { "hide": true }
}
```

## Recheck notices

The two public systems reports cite laws, bills and web pages. When one of those bills becomes law, or a new
law names a Code of Alabama section a report cites, an issue opens here naming the passages to check.

## How sorting works

`model/weights.json` holds word statistics from the 539 sources cited by the reports that carry a domain tag. In a test on
sources it had not seen, its first choice was right for 71% (67% from the title alone), and one of its first
two for 86%. Always guessing the commonest domain gets 38%. Items with too little to go on are shown as
"not sorted yet". The domain tags behind these figures are a draft.

## Work on it

Python 3.11 or newer, nothing to install:

```bash
python3 -m unittest discover -s tests   # no network
python3 -m watch.run                    # asks the sources, writes data/ and public/
python3 -m watch.run --build            # rebuilds public/ only
```

`tools/train.py` rebuilds the statistics and the list of cited laws when the reports change (needs PyYAML).

GitHub turns off scheduled runs after 60 days without activity in a repository; the daily save keeps this one active.

## Data format

`policy-feed.json` has `checked_at`, `domains`, `connected_systems`, `sources` (each with `ok`, `last_checked`, `note`), `items` and `laws`:

`id`, `title`, `source`, `source_url`, `date`, `type` (bill, rule, notice, funding notice, news), `jurisdiction` (Alabama, Federal),
`domain_ids` (none to two), `system_ids`, `status`, `first_seen`, and sometimes `last_action` and `comments_close`.

`laws` lists every new Alabama law, on any subject, whose title or description names a Code of Alabama section: `id`, `title`,
`source_url`, `date`, `code`. The coalition website's weekly check compares it with the laws on its Policy in effect list.
