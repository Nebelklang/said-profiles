"""Independent, offline boundary tests. Mutations are synthetic and in memory."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__" and "bible_scope" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_bible_scope as fixtures
from test_bible_scope import get, GTA, TLOU, SM
from bible_inheritance import parent_audit, included_editions


EXTRA = "the-last-of-us/works/tlou-left-behind"
OWNER = "bible:grand-theft-auto:"
HD = OWNER + "continuity-hd-universe"
LINE = OWNER + "line-mainline-games"
ROOT = OWNER + "franchise-grand-theft-auto"


def parent(path, digest, edit=None):
    raw = fixtures.read(path)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Recheck changed evidence before rebasing this fixture")
    obj = json.loads(raw)
    if edit:
        edit(obj)
        raw = json.dumps(obj).encode()
    return dict(id=OWNER + obj["layer"]["id"], kind="bible", path=path,
                sha256=hashlib.sha256(raw).hexdigest()), raw


def parents(edit=None):
    return {HD: parent("bibles/grand-theft-auto/continuities/hd-universe.json",
                       "0b5dbee797b7a6564552964aa56946d81cc157e170a81a79ae812fb85fcdac66", edit),
            LINE: parent("bibles/grand-theft-auto/lines/mainline-games.json",
                         "1bfd43cf100e849a8421e43240eb24a7a1a9b3f549a1a14159ff46dc1d12d0d3")}


class ParentChecks(unittest.TestCase):
    def test_existing_hd_world_is_not_global(self):
        report = parent_audit(*get(GTA), parents())
        self.assertEqual(report["missing"], [])
        self.assertEqual(report["upstream"], [ROOT])
        self.assertEqual(report["excluded"], [
            HD + "/fact-term-hd-universe-blaine-county",
            HD + "/fact-term-hd-universe-liberty-city"])
        self.assertEqual(report["explicit"], [])
        self.assertEqual(len(report["review"]), 2)

    def test_synthetic_explicit_scope(self):
        def include(obj):
            obj["entries"][1]["scope"]["works"].append("grand-theft-auto-6")
        self.assertEqual(parent_audit(*get(GTA), parents(include))["explicit"],
                         [HD + "/fact-term-hd-universe-liberty-city"])
        def other(obj):
            include(obj)
            obj["layer"]["scope_defaults"]["works"] = ["other"]
        self.assertEqual(parent_audit(*get(GTA), parents(other))["explicit"], [])

    def test_multi_continuity_and_duplicate_ids(self):
        def include(obj):
            obj["entries"][1]["scope"]["works"].append("grand-theft-auto-6")
        both = get(GTA, lambda o: o["work"]["continuities"].append("other"))
        self.assertEqual(parent_audit(*both, parents(include))["explicit"], [])
        with self.assertRaises(ValueError):
            parent_audit(*get(GTA), parents(lambda o: o["entries"].append(o["entries"][1])))

    def test_no_hidden_or_unbound_fact(self):
        for delta in [{"revealed_in": {"unit": "later"}}, {"preserve_ambiguity": True},
                      {"scope": {"works": ["grand-theft-auto-6"], "editions": ["other"]}},
                      {"status": "candidate"}, {"evidence": "inference"}, {"source": {}}]:
            def alter(obj):
                row = obj["entries"][1]
                row["scope"]["works"].append("grand-theft-auto-6")
                row.update(delta)
            self.assertEqual(parent_audit(*get(GTA), parents(alter))["explicit"], [])

    def test_no_accidental_franchise_binding(self):
        ps = parents()
        ps["bible:other:line-mainline-games"] = ps.pop(LINE)
        self.assertEqual(parent_audit(*get(GTA), ps)["missing"], [LINE])
        ps[LINE] = ps["bible:other:line-mainline-games"]
        ps[LINE][0]["path"] = "bibles/other/lines/mainline-games.json"
        with self.assertRaises(ValueError):
            parent_audit(*get(GTA), ps)

    def test_provenance(self):
        ps = parents()
        ps[HD] = ps[HD][0], ps[HD][1] + b" "
        with self.assertRaises(ValueError):
            parent_audit(*get(GTA), ps)
        with self.assertRaises(ValueError):
            parent_audit(*get(GTA), parents(lambda o: o["layer"]["parents"].append(
                "work-grand-theft-auto-6")))
        with self.assertRaises(ValueError):
            parent_audit(*get(GTA), parents(lambda o: o["continuity"].update(id="3d-universe")))


class PackageChecks(unittest.TestCase):
    def test_real_links_do_not_import_dates_or_terms(self):
        report = included_editions(*get(TLOU), *get(EXTRA))
        self.assertEqual(report["review"], [])
        self.assertEqual({(r["container"], r["included"]) for r in report["links"]}, {
            ("edition-tlou-remastered-ps4-2014", "edition-left-behind-remastered-2014"),
            ("edition-tlou-part-i-ps5-2022", "edition-left-behind-part-i-ps5-2022"),
            ("edition-tlou-part-i-pc-2023", "edition-left-behind-part-i-pc-2023")})
        for row in report["links"]:
            self.assertEqual(set(row), {"container", "included", "platforms", "sources"})
            self.assertTrue(row["sources"])

    def test_no_standalone_or_wrong_platform(self):
        for k in ("edition-left-behind-standalone-ps4-2015",
                  "edition-left-behind-ps3-dlc-2014", "edition-left-behind-part-i-pc-2023"):
            result = included_editions(*get(TLOU, edition="edition-tlou-part-i-ps5-2022"),
                                       *get(EXTRA, edition=k))
            self.assertEqual(result["links"], [])

    def test_no_one_way_edge(self):
        def edit(obj):
            obj["work"]["editions"][1].pop("includes_works")
        report = included_editions(*get(TLOU, edit), *get(EXTRA))
        self.assertEqual(len(report["links"]), 2)
        self.assertEqual(report["review"], ["edition-left-behind-remastered-2014"])
        def unlink(obj):
            obj["work"]["editions"][1].pop("included_in_edition")
        report = included_editions(*get(TLOU), *get(EXTRA, unlink))
        self.assertEqual(report["review"], ["edition-tlou-remastered-ps4-2014"])

    def test_no_cross_franchise_or_wrong_continuity(self):
        with self.assertRaises(ValueError):
            included_editions(*get(TLOU), *get(SM))
        with self.assertRaises(ValueError):
            included_editions(*get(TLOU), *get(EXTRA, lambda o:
                o["work"].update(continuities=["alternate"])))

    def test_medium_boundary(self):
        with self.assertRaises(ValueError):
            included_editions(*get(TLOU), *get(EXTRA, lambda o: o["work"].update(medium="film")))

    def test_platform_or_missing_source(self):
        for delta in [{"platforms": ["Windows PC"]}, {"source": {}}]:
            report = included_editions(*get(TLOU), *get(EXTRA, lambda o:
                o["work"]["editions"][1].update(delta)))
            self.assertEqual(report["review"], ["edition-left-behind-remastered-2014"])


if __name__ == "__main__":
    unittest.main()
