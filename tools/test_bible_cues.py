"""Independent data checks for the directed cues on reviewed relationships."""

import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__" and "dialogue_context" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))


WORKS = ['bibles/dontnod-quantic-narrative/works/detroit-become-human.json',
 'bibles/final-fantasy/works/ff-vii-remake.json',
 'bibles/god-of-war/works/gow-2018.json',
 'bibles/god-of-war/works/gow-ragnarok-2022.json',
 'bibles/marvel-cinematic-and-games/works/sm-2.json',
 'bibles/stasis/works/bone-totem.json',
 'bibles/the-last-of-us/works/tlou-game.json',
 'bibles/the-last-of-us/works/tlou-left-behind.json',
 'bibles/uncharted-tlou-naughty-dog/works/a-thiefs-end.json']


def check_pairs(documents):
    count = 0
    for path in WORKS:
        doc = documents[path]
        work = doc["work"]["id"]
        if path.split("/")[-1] != work + ".json":
            raise ValueError("Work identity mismatch")
        if path.split("/")[1] not in doc["work"]["franchises"]:
            raise ValueError("Franchise mismatch")
        for entry in doc["entries"]:
            people = entry.get("participants", [])
            cues = entry.get("address_cues", [])
            if len(people) != 2 or not entry.get("relationship"):
                if cues:
                    raise ValueError("Need a directed pair")
                continue
            if (entry["kind"] != "world_fact" or entry["status"] != "confirmed"
                    or entry["evidence"] != "source_backed"
                    or entry.get("scope", {}).get("works") != [work]
                    or entry.get("revealed_in") or entry.get("spoiler_policy")
                    or entry.get("preserve_ambiguity")
                    or not entry["source"]["url"].startswith("https://")):
                raise ValueError("Missing or gated relationship evidence")
            if not cues or len(set(people)) != 2:
                raise ValueError("Incomplete pair")
            seen = set()
            for cue in cues:
                a, b = cue["speaker"], cue["listener"]
                if {a, b} != set(people):
                    raise ValueError("Speaker or listener outside pair")
                if cue["evidence"] != "inference" or cue["locale"] != "de-DE":
                    raise ValueError("Expected German inference")
                if cue["stance"] not in {"familiar", "review", "formal"} or not cue["note_en"].strip():
                    raise ValueError("Invalid stance")
                if cue["situation"] not in {"official", "private", "public"} or not cue["setting"].strip():
                    raise ValueError("Invalid scene")
                key = (a, b, cue["setting"], cue["situation"])
                if key in seen:
                    raise ValueError("Duplicate direction")
                seen.add(key)
            if any((b, a, setting, situation) not in seen for a, b, setting, situation in seen):
                raise ValueError("Missing reverse direction")
            count += len(seen)
    return count


def load():
    root = Path(__file__).resolve().parents[1]
    return {path: json.loads((root / path).read_bytes()) for path in WORKS}


class CueTests(unittest.TestCase):
    def setUp(self):
        self.documents = load()
        self.cases = {e["id"]: e for doc in self.documents.values()
                      for e in doc["entries"] if e.get("address_cues")}

    def test_scoped_directions(self):
        self.assertEqual(check_pairs(self.documents), 70)
        self.assertEqual(len(self.cases), 30)

    def test_new_pairs_remain_directional_reviews(self):
        for key in ("gow-2018-profile-atreus-faye", "gow-2018-profile-sindri-faye",
                    "tlou-game-profile-tess-ellie", "sm-2-profile-peter-parker-miles-morales",
                    "sm-2-profile-peter-parker-curt-connors",
                    "ff-vii-remake-profile-cloud-strife-aerith-gainsborough",
                    "ff-vii-remake-profile-barret-wallace-tifa-lockhart",
                    "ff-vii-remake-profile-cloud-strife-barret-wallace"):
            row = self.cases[key]
            work, = row["scope"]["works"]
            doc, = [v for v in self.documents.values() if v["work"]["id"] == work]
            people = {r["subject"]["id"] for r in doc["entries"]
                      if r.get("subject", {}).get("type") == "character" and r.get("text_en")
                      and not r.get("revealed_in") and r.get("scope") == row["scope"]}
            self.assertTrue(set(row["participants"]) <= people)
            self.assertEqual({c["stance"] for c in row["address_cues"]}, {"review"})
            self.assertEqual(len({c["note_en"] for c in row["address_cues"]}), 2)

    def test_public_and_private_choices_are_separate(self):
        for key, before, extra in [
                ("bone-totem-fact-partners", "private", "official"),
                ("detroit-become-human-profile-connor-hank-anderson", "official", "private"),
                ("sm-2-profile-miles-morales-ganke-lee", "private", "public"),
                ("a-thiefs-end-profile-nathan-drake-sam-drake", "private", "public")]:
            row = self.cases[key]
            self.assertEqual(len(row["address_cues"]), 4)
            for person in row["participants"]:
                cues = {c["situation"]: c for c in row["address_cues"] if c["speaker"] == person}
                self.assertEqual(set(cues), {before, extra})
                self.assertEqual(cues[extra]["stance"], "review")
                self.assertNotEqual(cues[extra]["note_en"], cues[before]["note_en"])
                if before == "private":
                    self.assertEqual(cues[before]["stance"], "familiar")

    def test_scoped_review_notes(self):
        from dialogue_context import _cue_note
        count = exposed = 0
        for row in self.cases.values():
            for cue in row["address_cues"]:
                scope = dict(locale=cue["locale"], setting=cue["setting"], situation=cue["situation"],
                             speaker=cue["speaker"], to=[cue["listener"]], use="direct", number="singular")
                pairs = [(row["id"], cue)]
                note = _cue_note(scope, pairs)
                self.assertEqual(note, {"entry": row["id"], "evidence": "inference", "note": cue["note_en"]})
                count += 1
                exposed += int(cue["setting"] != "modern")
                self.assertIsNone(_cue_note(scope, pairs * 2))
                for delta in [{"speaker": cue["listener"], "to": [cue["speaker"]]},
                              {"use": "quoted"}, {"use": "generic"}, {"number": "plural"},
                              {"setting": "unknown"}, {"locale": "fr-FR"}, {"situation": "other"},
                              {"to": [cue["listener"], "third"]}]:
                    self.assertIsNone(_cue_note(dict(scope, **delta), pairs))
        self.assertEqual((count, exposed), (70, 42))

    def test_invalid_notes_cannot_select_an_address(self):
        from dialogue_context import _cue_note
        row = self.cases["gow-2018-profile-kratos-atreus"]
        cue = row["address_cues"][0]
        scope = dict(locale=cue["locale"], setting=cue["setting"], situation=cue["situation"],
                     speaker=cue["speaker"], to=[cue["listener"]], use="direct", number="singular")
        self.assertIsNone(_cue_note(scope, []))
        for delta in [{"note_en": " "}, {"evidence": "source_backed"}, {"stance": "force"},
                      {"speaker": "unrelated"}, {"listener": "unknown"}, {"setting": "modern"}]:
            self.assertIsNone(_cue_note(scope, [(row["id"], dict(cue, **delta))]))

    def test_asymmetry(self):
        cues = self.cases["detroit-become-human-profile-kara-alice"]["address_cues"]
        self.assertEqual({c["speaker"]: c["stance"] for c in cues},
                         {"character:kara": "familiar", "character:alice": "review"})

    def test_family_and_public_contexts(self):
        cues = self.cases["sm-2-profile-miles-morales-rio-morales"]["address_cues"]
        self.assertEqual(len(cues), 4)
        self.assertEqual({(c["situation"], c["stance"]) for c in cues},
                         {("private", "familiar"), ("official", "review")})

    def test_reject_unsupported_authority_and_cross_pair(self):
        cue = self.cases["bone-totem-fact-partners"]["address_cues"][0]
        for field, invalid in (("evidence", "source_backed"), ("listener", "character:other"),
                               ("locale", "fr-FR"), ("setting", ""), ("stance", "force")):
            old = cue[field]
            cue[field] = invalid
            with self.assertRaises(ValueError):
                check_pairs(self.documents)
            cue[field] = old

    def test_reject_removed_direction(self):
        self.cases["tlou-game-profile-joel-ellie"]["address_cues"].pop()
        with self.assertRaisesRegex(ValueError, "reverse"):
            check_pairs(self.documents)

    def test_reject_spoiler_or_other_work(self):
        pair = self.cases["gow-2018-profile-kratos-atreus"]
        pair["revealed_in"] = {"unit": "later"}
        with self.assertRaises(ValueError):
            check_pairs(self.documents)
        del pair["revealed_in"]
        pair["scope"] = {"works": ["gow-ragnarok-2022"]}
        with self.assertRaises(ValueError):
            check_pairs(self.documents)


if __name__ == "__main__":
    unittest.main()
