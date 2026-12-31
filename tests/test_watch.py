"""Runs on saved samples, never on the network. legiscan_made_up and congress_made_up are invented
records in the shape those services document; register and admh are real entries."""
import json
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from unittest import mock

from watch import open_issues, run, sorter, sources, words

S = Path(__file__).parent / "samples"
DAY = date(2027, 2, 10)


def js(n):
    return json.loads((S / n).read_text())


class Sources(unittest.TestCase):
    def test_legiscan(self):
        got = {i["id"]: i for i in sources.parse_legiscan(js("legiscan_made_up.json"), DAY)}
        self.assertEqual(set(got), {"al-bill-1", "al-bill-2", "al-bill-4", "al-bill-5"})
        self.assertEqual([got[f"al-bill-{n}"]["status"] for n in (1, 2, 4, 5)], ["Introduced", "Enacted", "Adopted", "Passed first chamber"])
        self.assertEqual(got["al-bill-2"]["bill_key"], "2027:SB9")

    def test_finished_session_keeps_only_what_passed(self):
        got = sources.parse_legiscan(js("legiscan_made_up.json"), date(2028, 1, 5))
        self.assertEqual({i["status"] for i in got}, {"Enacted", "Adopted"})

    def test_new_laws_name_code_sections(self):
        got = sources.new_laws(js("legiscan_made_up.json"))
        self.assertEqual([(x["id"], x["code"]) for x in got], [("al-bill-2", ["22-52-10.4"])])  # enacted only, no resolutions

    def test_session_read(self):
        self.assertEqual(sources.session_read(js("legiscan_made_up.json")), "2027 Regular Session (2027): 5 bills read")

    def test_legiscan_refusal(self):
        with self.assertRaises(sources.SourceError):
            sources.parse_legiscan({"status": "ERROR"}, DAY)

    def test_congress(self):
        a, b = sources.parse_congress(js("congress_made_up.json"))
        self.assertEqual((a["title"], a["status"]), ("H.R. 100: Mental Health Sample Act", "In committee"))
        self.assertEqual(a["source_url"], "https://www.congress.gov/bill/120th-congress/house-bill/100")
        self.assertEqual(b["status"], "Enacted")

    def test_congress_number(self):
        for d, n in ((date(2026, 12, 30), 119), (date(2027, 1, 2), 119), (date(2027, 1, 3), 120), (date(2028, 1, 1), 120)):
            self.assertEqual(sources.congress_number(d), n)
        self.assertEqual([sources.ordinal(n) for n in (111, 119, 121, 122)], ["111th", "119th", "121st", "122nd"])

    def test_register(self):
        got = {i["id"][3:]: i for i in sources.parse_register(js("register.json"))}
        for out in ("2026-26032", "2026-21820", "2026-25252", "2026-23130", "2026-21505"):
            self.assertNotIn(out, got)
        for inn in ("2026-22123", "2026-10292", "2026-24578", "2026-18167"):
            self.assertIn(inn, got)

    def test_routine_notices(self):
        for t in ("National Institute of Mental Health; Notice of Meeting", "Behavioral Health; Notice of Closed Meetings",
                  "Mental Health Scientific Merit Review Board", "Solicitation of Nominations for Appointment"):
            self.assertTrue(words.ROUTINE.search(t), t)
        self.assertFalse(words.ROUTINE.search("Availability of Funds for Community Mental Health Centers"))

    def test_admh(self):
        got = sources.parse_admh((S / "admh.xml").read_bytes())
        self.assertEqual([i["title"] for i in got], [
            "Memo 27-MHSU-02: Serving Individuals without a Social Security Number (SSN)",
            "National Red Ribbon Week – Make a Difference. Be a Hero. Stay Drug Free"])

    def test_reflector_leaves_out_deaths_opinion_and_other_news(self):
        got = sources.parse_reflector((S / "reflector.xml").read_bytes())
        self.assertEqual(len(got), 1)
        self.assertIn("funding", got[0]["title"])
        self.assertFalse(words.HARM.search("Alabama suicide prevention bill advances"))

    def test_links_must_be_on_the_source(self):
        self.assertIsNone(sources.official("javascript:alert(1)", "legiscan.com"))
        self.assertIsNone(sources.official("https://legiscan.com.example.org/x", "legiscan.com"))
        self.assertIsNone(sources.official("http://legiscan.com/x", "legiscan.com"))

    def test_unsafe_xml_is_refused(self):
        with self.assertRaises(sources.SourceError):
            list(sources.rss(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>'))

    def test_errors_never_show_the_key(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("https://x/?key=SECRET")):
            with self.assertRaises(sources.SourceError) as c:
                sources.get("https://x/", {"key": "SECRET"})
        self.assertNotIn("SECRET", str(c.exception))


class Sorting(unittest.TestCase):
    def test_clear_cases(self):
        m = sorter.load()
        for text, want in (("Counseling Compact, licensed professional counselors", "workforce"),
                           ("988 comprehensive behavioral health crisis communication system", "crisis-and-acute-care"),
                           ("Medicaid Managed Care State Directed Payments", "financing-and-coverage"),
                           ("Special Registrations for Telemedicine", "access-and-service-delivery"),
                           ("Community Mental Health Services Block Grant", "financing-and-coverage"),
                           ("Mental health; involuntary commitment, probate judge", "policy-and-governance")):
            self.assertEqual(sorter.sort_item(text, m)[0], want, text)

    def test_too_little_to_go_on(self):
        self.assertEqual(sorter.sort_item("Serving Individuals without a Social Security Number (SSN)", sorter.load()), [])


class Run(unittest.TestCase):
    def setUp(self):
        self.model = sorter.load()
        self.cited = [{"report": "alabama", "ref": 1, "title": "Code of Alabama 22-52-10.4", "url": "https://x", "sections": ["d1"], "bills": [], "acts": [], "code": ["22-52-10.4"]}]

    def test_recheck_only_once_and_only_when_law(self):
        found, items = sources.parse_legiscan(js("legiscan_made_up.json"), DAY), {}
        notes = run.merge(items, found, self.model, {}, self.cited, DAY)
        self.assertEqual([n["id"] for n in notes], ["al-bill-2"])
        self.assertEqual(run.merge(items, found, self.model, {}, self.cited, DAY), [])
        title, body = next(open_issues.drafts({"recheck": notes, "failing": []}))
        self.assertIn("SB9", title)
        self.assertIn("reference 1", body)

    def test_published_fields_only(self):
        items = {}
        run.merge(items, sources.parse_legiscan(js("legiscan_made_up.json"), DAY), self.model, {}, [], DAY)
        for i in items.values():
            self.assertLessEqual(set(i), set(run.ORDER))

    def test_legiscan_is_asked_once_a_day(self):
        src = next(s for s in sources.SOURCES if s["id"] == "legiscan-al")
        st = {"legiscan-al": {"last_try": "2027-02-10T10:17:00+00:00"}}
        self.assertFalse(sources.too_soon(src, {}, "2027-02-10T10:17:00+00:00"))
        self.assertTrue(sources.too_soon(src, st, "2027-02-10T15:00:00+00:00"))
        self.assertFalse(sources.too_soon(src, st, "2027-02-11T10:10:00+00:00"))
        self.assertTrue(sources.too_soon(src, st, "2027-02-10T11:00:00+00:00", by_hand=True))
        self.assertFalse(sources.too_soon(src, st, "2027-02-10T12:00:00+00:00", by_hand=True))

    def test_corrections(self):
        items, fixes = {}, {"al-bill-1": {"hide": True}, "al-bill-2": {"domain_ids": ["workforce"]}}
        run.merge(items, sources.parse_legiscan(js("legiscan_made_up.json"), DAY), self.model, fixes, [], DAY)
        run.tidy(items, fixes, DAY)
        self.assertNotIn("al-bill-1", items)
        self.assertEqual(items["al-bill-2"]["domain_ids"], ["workforce"])

    def test_bills_end_with_their_congress(self):
        items = {"us-bill-119-hr1": {"date": "2026-12-01", "type": "bill", "status": "In committee"}}
        self.assertEqual(run.tidy(items, {}, DAY)["us-bill-119-hr1"]["status"], "Ended with the 119th Congress")

    def test_one_broken_source_keeps_old_items(self):
        old = [{"id": "admh-x", "title": "t", "source": "s", "source_url": "https://mh.alabama.gov/x/", "date": "2027-02-01", "type": "notice",
                "jurisdiction": "Alabama", "domain_ids": [], "system_ids": [], "status": "Press release", "first_seen": "2027-02-01"}]
        saved = {}
        def read(p, d):
            return {"data/items.json": old, "data/state.json": {}, "config/corrections.json": {}, "config/cited.json": []}.get(p, d)
        def down(_):
            raise sources.SourceError("down")
        srcs = [{**s, "run": down} for s in sources.SOURCES]
        with mock.patch.object(run, "read", read), mock.patch.object(run, "write", lambda p, d: saved.__setitem__(p, d)), \
                mock.patch.object(sources, "SOURCES", srcs), mock.patch("builtins.print"):
            self.assertFalse(run.collect(DAY, "2027-02-10T10:00:00+00:00", {}))
        self.assertEqual(saved["data/items.json"], old)
        self.assertIsNone(saved["data/state.json"]["congress"]["ok"])
        self.assertFalse(saved["data/state.json"]["admh"]["ok"])

    def test_health_and_family_systems(self):
        self.assertEqual(words.systems("Mental health care in rural hospitals"), ["physical-health-care"])
        self.assertEqual(words.systems("Support for family caregivers"), ["family-friends-and-community"])
        self.assertEqual(words.systems("Licensing of marriage and family therapists"), [])

    def test_rss_is_valid_and_escaped(self):
        f = {"title": "t", "about": "a", "checked_at": "2027-02-10T10:00:00+00:00", "domains": [{"id": "workforce", "label": "Workforce"}],
             "items": [{"id": "x", "title": "A <b> & c", "source": "s", "source_url": "https://x/", "date": "2027-02-01", "status": None, "first_seen": "2027-02-01", "domain_ids": ["workforce"]}]}
        self.assertEqual(ET.fromstring(run.rss(f)).findtext("./channel/item/title"), "A <b> & c")


if __name__ == "__main__":
    unittest.main()
