"""Check character, group and edition boundaries against the published work records."""
import hashlib
import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__" and "bible_scope" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from bible_titles import resolve
from bible_scope import character, collective, editions


GTA = "grand-theft-auto/works/grand-theft-auto-6"
TLOU = "the-last-of-us/works/tlou-game"
SM = "marvel-cinematic-and-games/works/sm-2"
FF = "final-fantasy/works/ff-vii-remake"
UC = "uncharted-tlou-naughty-dog/works/a-thiefs-end"
GOW = "god-of-war/works/gow-2018"


def read(path):
    return (Path(__file__).resolve().parents[1] / path).read_bytes()


def get(name, edit=None, **filters):
    path = "bibles/" + name + ".json"
    raw = read(path)
    obj = json.loads(raw)
    if edit:
        edit(obj)
        raw = json.dumps(obj).encode()
    w = obj["work"]
    # The fixture needs only existing keys of work_search_record.
    row = dict(title=w["title_en"], medium=w["medium"], year=w["year"],
               continuities=w["continuities"], editions={})
    for e in w["editions"]:
        if isinstance(e, dict):
            row["editions"][e["id"]] = e.get("title_en", e["id"])
    loc = dict(kind="bible", path=path, work=row, sha256=hashlib.sha256(raw).hexdigest(),
               id="bible:" + name.split("/")[0] + ":" + obj["layer"]["id"])
    index = dict(schema="said.profiles.index.v2", profiles=[loc])
    hit, = resolve(index, row["title"], **filters)["matches"]
    return hit, raw


class Scoped(unittest.TestCase):
    def test_unattested_projection_never_selects_a_character(self):
        hit, raw = get(GTA)
        for delta in [{"matched": [["alias", "Unrecorded title"]]}, {"matched": []},
                      {"edition": "other", "edition_title": "Other"},
                      {"edition_title": "Ultimate Edition"},
                      {"edition": "grand-theft-auto-6-edition-ultimate", "edition_title": "Other"}]:
            with self.assertRaises(ValueError):
                character(dict(hit, **delta), raw, "Nate")
            with self.assertRaises(ValueError):
                editions(dict(hit, **delta), raw)

    def test_explicit_language_field_and_alias(self):
        def extend(obj):
            obj["work"].update(title_de="Testtitel", aliases=["Alternative"])
        hit, raw = get(GTA, extend)
        for name in ("Testtitel", "Alternative"):
            altered = dict(hit, matched=[["alias", name]])
            self.assertEqual(character(altered, raw, "Nate")["status"], "unique")
        with self.assertRaises(ValueError):
            character(dict(hit, matched=[["alias", "Testtitel"], ["alias", "Alternative"]]), raw, "Nate")

    def test_ambiguity_and_alias_boundaries(self):
        for key in ("preserve_ambiguity", "spoiler_policy", "revealed_in"):
            for variant in (True, False):
                def edit(obj):
                    row, = [e for e in obj["entries"] if e["subject"]["id"] == "character:roxy-rashad"]
                    target = row["name_variants"][0] if variant else row
                    target[key] = True
                self.assertEqual(character(*get(GTA, edit), "Roxy")["status"], "review")

    def test_explicit_edition_does_not_change_role(self):
        pair = get(GTA, edition="grand-theft-auto-6-edition-ultimate")
        self.assertEqual(character(*pair, "Nate")["status"], "unique")
        self.assertEqual(editions(*pair)["matches"][0]["id"], "grand-theft-auto-6-edition-ultimate")

    def test_explicit_aliases_only(self):
        hit, raw = get(GTA)
        for label, slug in [("Mo", "moses-mo-watkins"), ("Cisco", "francisco-cisco-delgado"),
                            ("Nate", "nathan-nate-bozer"), ("Roxy", "roxy-rashad")]:
            result = character(hit, raw, label)
            self.assertEqual(result["status"], "unique")
            item, = result["matches"]
            self.assertEqual(item["id"], "character:" + slug)
            self.assertNotIn("stance", item)
        for word in ("Real Dimez", "Heder", "Caminos", "Watkins", "Mo Watkins"):
            self.assertEqual(character(hit, raw, word)["status"], "missing")

    def test_ambiguous_names(self):
        def collision(obj):
            rows = {r["subject"]["id"]: r for r in obj["entries"]}
            rows["character:roxy-rashad"]["name_variants"][0]["name"] = "Nate"
        result = character(*get(GTA, collision), "nate")
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["matches"]), 2)

    def test_no_spoiler_or_cross_work_transfer(self):
        self.assertEqual(character(*get(GTA), "Lucia Caminos")["status"], "review")
        self.assertEqual(character(*get(UC), "Nate")["matches"][0]["id"], "character:nathan-drake")
        self.assertEqual(character(*get(GTA), "Nate")["matches"][0]["id"],
                         "character:nathan-nate-bozer")
        self.assertEqual(character(*get(TLOU), "Nate")["status"], "missing")
        def move(obj):
            row, = [e for e in obj["entries"] if e["subject"]["id"] == "character:roxy-rashad"]
            row["scope"]["works"] = ["other"]
        self.assertEqual(character(*get(GTA, move), "Roxy")["status"], "review")

    def test_duo_reference_is_not_a_person_or_an_address(self):
        pair = get(GTA)
        result = collective(*pair, "Real Dimez")
        self.assertEqual(result["status"], "unique")
        item, = result["matches"]
        self.assertEqual(item["members"], ["character:bae-luxe", "character:roxy-rashad"])
        self.assertEqual(item["address_status"], "review")
        self.assertFalse({"speaker", "listener", "to", "form", "stance", "number"} & set(item))
        self.assertEqual(character(*pair, "Real Dimez")["status"], "missing")
        self.assertEqual(collective(*pair, "Roxy")["status"], "missing")
        self.assertEqual(collective(*get(SM), "Real Dimez")["status"], "missing")

    def test_no_inferred_membership(self):
        for delta in [{"status": "candidate"}, {"scope": {"works": ["elsewhere"]}},
                      {"participants": ["character:bae-luxe", "character:missing"]},
                      {"participants": ["character:bae-luxe"] * 2}, {"preserve_ambiguity": True}]:
            def edit(obj):
                band, = [e for e in obj["entries"] if "collective" in e]
                band.update(delta)
            result = collective(*get(GTA, edit), "Real Dimez")
            self.assertEqual((result["status"], result["matches"]), ("review", []))
        def hide_member(obj):
            next(r for r in obj["entries"] if r["subject"]["id"] == "character:bae-luxe"
                 )["revealed_in"] = {"chapter": 3}
        self.assertEqual(collective(*get(GTA, hide_member), "Real Dimez")["status"], "review")

    def test_titles_do_not_decide_politeness(self):
        pair = get(GTA)
        for label in ("Captain Aldo Méndez", "Deputy Sarah Fitzroy", "Pilot Pete", "The Hitman"):
            item, = character(*pair, label)["matches"]
            self.assertEqual(item["label_review"]["evidence"], "inference")
            self.assertEqual(set(item["review_needed"]), {"description", "relationships", "address"})
            self.assertFalse({"form", "stance", "rank", "title_de"} & set(item))
        for guess in ("Captain", "Deputy", "Aldo Méndez", "Pete", "Hitman"):
            self.assertEqual(character(*pair, guess)["status"], "missing")
        self.assertIn("address", character(*pair, "Nate")["matches"][0]["review_needed"])
        self.assertNotIn("review_needed", character(*get(UC), "Nate")["matches"][0])

    def test_guest_and_label_are_not_duo_members(self):
        _, raw = get(GTA)
        rows = json.loads(raw)["entries"]
        group, = [e for e in rows if e.get("collective")]
        for person in group["participants"]:
            for guest in ("character:dre-quan-priest", "character:dwnply"):
                pair, = [r for r in rows if set(r.get("participants", [])) == {person, guest}]
                cues = [c for c in pair["address_cues"] if c["situation"] == "public"]
                self.assertEqual(len(cues), 2)
                self.assertEqual({c["stance"] for c in cues}, {"review"})
                self.assertNotIn("collective", pair)

    def test_credit_is_not_biography(self):
        _, raw = get(GTA)
        rows = [r for r in json.loads(raw)["entries"] if r["subject"]["type"] == "character"]
        self.assertEqual(len(rows), len({r["subject"]["id"] for r in rows}))
        self.assertEqual(len(rows), 57)
        open_rows = [r for r in rows if not r.get("text_en")]
        self.assertEqual(len(open_rows), 46)
        for row in open_rows:
            self.assertEqual(set(row["review_needed"]), {"description", "relationships", "address"})

    def test_direction_and_situation(self):
        _, raw = get(GTA)
        cues = {}
        for row in json.loads(raw)["entries"]:
            for cue in row.get("address_cues", []):
                pair = cue["speaker"], cue["listener"]
                self.assertEqual(set(pair), set(row["participants"]))
                self.assertEqual(cue["evidence"], "inference")
                self.assertEqual((cue["locale"], cue["setting"]), ("de-DE", "modern"))
                key = (*pair, cue["situation"])
                self.assertNotIn(key, cues)
                cues[key] = cue["stance"]
        self.assertEqual(len(cues), 42)
        for a, b, situation in cues:
            self.assertIn((b, a, situation), cues)
        pair = ("character:jason-duval", "character:lucia-caminos")
        self.assertEqual(cues[(*pair, "private")], "familiar")
        self.assertEqual(cues[(*pair, "public")], "review")

    def test_same_edition_two_dates(self):
        hit, data = get(TLOU, edition_title="The Last of Us Remastered")
        for region, day, source in [("North America", "2014-07-29", "/2014/07/29/"),
                                    ("Europe", "2014-07-30", "/archive/2014/06/10/")]:
            result = editions(hit, data, region=region, release_year=2014)
            self.assertEqual(result["status"], "unique")
            row, = result["matches"][0]["releases"]
            self.assertEqual((row["region"], row["date"]), (region, day))
            self.assertIn(source, row["source"])
        self.assertEqual(editions(hit, data, region="Europe", release_year=2013)["status"], "missing")

    def test_year_bound_to_region(self):
        def edit(obj):
            obj["work"]["editions"][1]["regional_releases"][0]["release_date"] = "2015-01-01"
        hit, raw = get(TLOU, edit, edition_title="The Last of Us Remastered")
        self.assertEqual(editions(hit, raw, region="Europe", release_year=2014)["status"], "missing")
        self.assertEqual(editions(hit, raw, region="Europe", release_year=2015)["status"], "unique")

    def test_same_label_across_platforms(self):
        hit, data = get(TLOU)
        self.assertEqual(editions(hit, data, platform="PlayStation 5")["matches"][0]["id"],
                         "edition-tlou-part-i-ps5-2022")
        self.assertEqual(editions(hit, data, platform="Windows PC", release_year=2022)["status"],
                         "missing")
        result = editions(*get(SM), platform="Windows", line="insomniac-spider-man-games")
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["matches"]), 2)
        self.assertEqual(editions(*get(SM), line="mainline-games")["status"], "missing")

    def test_date_region_does_not_mean_dub(self):
        row, = editions(*get(FF), platform="PlayStation 5", region="JP")["matches"]
        self.assertEqual(row["id"], "edition:ff-vii-remake:intergrade-2021")
        self.assertNotIn("locale", row)
        self.assertEqual(editions(*get(FF), platform="PlayStation 5", region="DE")["status"], "missing")

    def test_no_guess_from_storefront(self):
        pair = get(GTA, edition="edition-grand-theft-auto-6-ps5-standard")
        self.assertEqual(editions(*pair, region="DE")["status"], "review")
        self.assertEqual(editions(*pair, release_year=2026)["status"], "review")
        self.assertEqual(editions(*pair, platform="Xbox Series X|S")["status"], "missing")

    def test_partial_sources(self):
        self.assertEqual(len(editions(*get(UC))["review"]), 7)
        self.assertEqual(len(editions(*get(GOW))["review"]), 3)
        def remove(obj):
            del obj["work"]["editions"][2]["source"]
        result = editions(*get(TLOU, remove), platform="Windows PC")
        self.assertEqual(result["status"], "review")
        self.assertEqual(len(result["matches"]), 1)

    def test_ownership_and_stale_bytes(self):
        hit, data = get(GTA)
        for altered in [dict(hit, profile="bible:grand-theft-auto:work-other"),
                        dict(hit, franchise="other"), dict(hit, continuities=["other"])]:
            with self.assertRaises(ValueError):
                editions(altered, data)
        with self.assertRaises(ValueError):
            editions(hit, data + b" ")
        with self.assertRaises(ValueError):
            editions(hit, data, release_year=True)
        with self.assertRaises(ValueError):
            editions(*get(GTA, lambda o: o["layer"]["scope_defaults"].update(lines=["other"])))

    def test_inherited_restrictions(self):
        def scoped(**limits):
            return get(SM, lambda o: o["layer"]["scope_defaults"].update(limits))
        for limits in (dict(locale="ja-JP"), dict(work="other"), dict(edition="other"),
                       dict(media=["film"]), dict(lines=[]), dict(branches=["b"])):
            with self.assertRaises(ValueError):
                character(*scoped(**limits), "Peter Parker")
        self.assertEqual(character(*scoped(media=["game"]), "Peter Parker")["status"], "unique")

    def test_duplicate_editions(self):
        def repeat(obj):
            rows = obj["work"]["editions"]
            rows.append(rows[0])
        with self.assertRaises(ValueError):
            editions(*get(GTA, repeat))


if __name__ == "__main__":
    unittest.main()
