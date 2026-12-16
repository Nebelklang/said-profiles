"""Run with python -I -B tools/test_bible_context.py (SDK tests need said)."""

from argparse import Namespace
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_bible_context as ex
from dialogue_context import address, compact, pages

try:
    from said.core import bible as sdk
except ModuleNotFoundError as error:
    if error.name != "said":
        raise
    sdk = None


def options(franchise="stasis", work="bone-totem", locale="de-DE"):
    return Namespace(root=ex.ROOT, franchise=franchise, work=work, edition="original-release",
                     locale=locale, localization_line="game-l10n", term=[], fact=[], voice=[],
                     reuse=[], steam_app=None, gog_product=None, playstation_product=None,
                     apple_tv_offer=None)


PRIVATE = dict(speaker="partner", to=["spouse"], setting="modern", situation="private",
               branch="main", phase="arrival", use="direct")


class DialogueTests(unittest.TestCase):
    def guide(self, locale="de-DE", **kw):
        return address(options(locale=locale), {**PRIVATE, **kw}, {"spouses"})

    def test_scoped_relationship(self):
        view = {}
        bundle = ex.export(options(), scene=PRIVATE, view=view)
        self.assertEqual(len(bundle["layers"][0]["entries"]), 3)
        info = view["dialogue"]
        self.assertEqual(info["names"], {"partner": "Mac", "spouse": "Charlie"})
        self.assertEqual((info["status"], info["form"]), ("suggestion", "du"))
        self.assertEqual(info["paradigm"]["dative"], "dir")
        self.assertEqual(self.guide(situation="public")["status"], "review")
        self.assertEqual(self.guide(stance="formal")["form"], "Sie")
        for field in ("unknown", "generic", "quoted", "self"):
            self.assertNotIn("form", self.guide(use=field))
        self.assertNotIn("form", self.guide(setting="historical"))
        self.assertNotIn("form", self.guide(number="unknown"))
        self.assertNotIn("form", self.guide(stance="ironic"))
        with self.assertRaises(ValueError):
            self.guide(to=["a", "b"], number="singular")

    def test_delivery_is_local_to_this_scene(self):
        normal = self.guide(situation="official", relationship="professional-distance")
        self.assertEqual(normal["form"], "Sie")
        approved = dict(key=normal["key"], rule=normal["rule"], ref="hallway")
        for fields in (dict(urgency="emergency"), dict(speaker_style="blunt")):
            alarm = self.guide(situation="official", relationship="professional-distance",
                               history=[approved], **fields)
            self.assertEqual(alarm["status"], "review")
            self.assertNotIn("form", alarm)
            self.assertIn("delivery", alarm)
        self.assertEqual(self.guide(situation="official", relationship="professional-distance",
                                    history=[approved])["status"], "project")

    def test_direction_phase_and_overrides(self):
        approved = dict(key=self.guide()["key"], rule="de-address-formal-number-neutral", ref="unit-5")
        self.assertEqual(self.guide(history=[approved])["status"], "project")
        for change in (dict(speaker="spouse", to=["partner"]), dict(phase="later"),
                       dict(branch="other"), dict(situation="public"), dict(locale="fr-FR")):
            self.assertNotEqual(self.guide(history=[approved], **change)["status"], "project")
        other = dict(approved, rule="de-address-familiar-singular")
        self.assertEqual(self.guide(history=[approved, other])["status"], "review")
        bad = dict(approved, rule="de-address-familiar-plural")
        self.assertEqual(self.guide(history=[bad])["status"], "review")

    def test_languages(self):
        for tag, singular, group, formal in [
                ("de-DE", "du", "ihr", "Sie"), ("fr-FR", "tu", "vous", "vous"),
                ("es-ES", "tú", "vosotros", "usted"), ("es-419", "tú", "ustedes", "usted"),
                ("it-IT", "tu", "voi", "Lei"), ("ru-RU", "ты", "вы", "вы")]:
            with self.subTest(locale=tag):
                self.assertEqual(self.guide(tag)["form"], singular)
                self.assertEqual(self.guide(tag, to=["a", "b"], stance="familiar")["form"], group)
                self.assertEqual(self.guide(tag, stance="formal")["form"], formal)
        self.assertEqual(self.guide("ja-JP", stance="formal")["style"], "teineigo")
        self.assertIn("u", self.guide("nl-NL", stance="formal")["form"]["subject"])
        self.assertEqual(self.guide("zz-ZZ")["status"], "review")

    def test_scoped_character_profiles(self):
        for b, w, speaker, listener in (
                ("god-of-war", "gow-2018", "kratos", "atreus"),
                ("god-of-war", "gow-ragnarok-2022", "atreus", "kratos"),
                ("the-last-of-us", "tlou-game", "sam", "henry"),
                ("the-last-of-us", "tlou-left-behind", "ellie", "riley"),
                ("marvel-cinematic-and-games", "sm-2", "miles-morales", "rio-morales"),
                ("dontnod-quantic-narrative", "detroit-become-human", "connor", "hank-anderson"),
                ("final-fantasy", "ff-vii-remake", "cloud-strife", "tifa-lockhart"),
                ("uncharted-tlou-naughty-dog", "a-thiefs-end", "sam-drake", "nathan-drake")):
            with self.subTest(work=w):
                view = {}
                scene = dict(PRIVATE, speaker="character:" + speaker, to=["character:" + listener])
                bundle = ex.export(options(b, w), scene=scene, view=view)
                self.assertNotIn("missing_profiles", view["dialogue"])
                self.assertEqual(len(bundle["layers"][0]["entries"]), 3)
                if speaker == "connor":
                    self.assertEqual(view["dialogue"]["status"], "review")
                if sdk:
                    self.assertEqual(len(packet(bundle)["entries"]), 3)


def packet(bundle):
    row = {"id": "test-line", "source": "You?"}
    content = sdk._normalized(bundle, [row["id"]])
    config = {"target_locale": "de-DE", "source_locale": "en-US",
              "source": {"sha256": hashlib.sha256(row["source"].encode()).hexdigest()}}
    return sdk._packet({"revision": 1, "content": content}, config, row, {row["id"]: row}, [])


def selection(b="stasis", w="bone-totem"):
    args = options(b, w)
    root = args.root / "bibles" / b
    terms = json.loads((root / "localization/de-DE/game-l10n" / (w + ".json")).read_bytes())
    facts = json.loads((root / "works" / (w + ".json")).read_bytes())
    args.term = [r["id"] for r in terms["entries"]]
    args.fact = [r["id"] for r in facts["entries"] if r["id"].startswith(w + "-fact-")]
    return args


class ExportTests(unittest.TestCase):
    def test_unit_requires_direct_dialogue(self):
        args = options()
        self.assertNotIn("units", ex.export(args, scene=PRIVATE, view={})["profile"])
        args.unit = "line001"
        for scene in (None, dict(PRIVATE, use="quoted"), dict(PRIVATE, to=[]),
                      dict(PRIVATE, to=["partner"])):
            with self.subTest(scene=scene), self.assertRaisesRegex(ValueError, "--unit"):
                ex.export(args, scene=scene, view={})
        group = dict(PRIVATE, to=["spouse", "guest"], speaker_style="blunt")
        result = ex.export(args, scene=group, view={})
        self.assertNotIn("listener", result["profile"]["units"]["line001"]["conditions"])
        args.unit = " "
        with self.assertRaisesRegex(ValueError, "--unit"):
            ex.export(args, scene=PRIVATE, view={})

    @unittest.skipUnless(sdk, "Requires the SAID SDK")
    def test_unit_delivery_in_sdk(self):
        from said.text import job

        args = options()
        args.unit = "scene/line001"
        for cue, mode in (({"urgency": "emergency"}, "emergency"), ({"speaker_style": "blunt"}, "blunt")):
            with self.subTest(cue=cue), TemporaryDirectory() as folder:
                scene = dict(PRIVATE, context="Local note", **cue)
                bundle = ex.export(args, scene=scene, view={})
                expected = dict(speaker="partner", listener="spouse", use="direct", situation="private", **cue)
                self.assertEqual(bundle["profile"]["units"], {args.unit: {"conditions": expected}})
                root = Path(folder)
                source = root / "source.json"
                source.write_text(json.dumps({args.unit: "Come this way.", "other": "Come this way."}))
                job.create_job(root / "job", source, "json", "en", "de-DE")
                sdk.install(root / "job", json.loads(ex.blob(bundle)))
                entries = {row["id"]: row for row in job.briefing(root / "job")["entries"]}
                row = entries[args.unit]
                self.assertEqual(row["context"]["bible"]["query"]["conditions"], expected)
                self.assertEqual(row["address_direction"]["mode"], mode)
                self.assertNotIn("address_direction", entries["other"])

    def test_scoped_legacy_characters(self):
        for b, w, speaker, listener in (
                ("judgment", "judgment-2018", "yagami", "kaito"),
                ("baldurs-gate-forgotten-realms", "baldurs-gate", "minsc", "imoen")):
            view = {}
            scene = dict(PRIVATE, speaker="character:" + speaker, to=["character:" + listener])
            result = ex.export(options(b, w), scene=scene, view=view)
            self.assertEqual(len(result["layers"][0]["entries"]), 2)
            self.assertNotIn("missing_profiles", view["dialogue"])
            if sdk:
                self.assertEqual(len(packet(result)["entries"]), 2)
        gated = options("the-last-of-us", "tlou-game")
        gated.fact = ["game-character-joel"]
        with self.assertRaises(ValueError):
            ex.export(gated)

    def test_find_and_scope(self):
        args = options()
        args.find = "charlie"
        self.assertIn(["term", "de-bone-totem-spouse", "spouse", "Charlie"], ex.export(args))
        args.edition = "wrong-edition"
        with self.assertRaises(ValueError):
            ex.export(args)
        args = options("the-last-of-us", "tlou-hbo-season-1")
        args.localization_line = None
        args.find = "Joel"
        with self.assertRaisesRegex(ValueError, "localization line"):
            ex.export(args)

    def test_incomplete_cast(self):
        view = {}
        ex.export(options(), scene=dict(PRIVATE, to=["unidentified"]), view=view)
        self.assertEqual(view["dialogue"]["missing_profiles"], ["unidentified"])
        self.assertEqual(view["dialogue"]["status"], "review")

    def test_bounded_recovery(self):
        args = selection()
        view = {}
        bundle = ex.export(args, view=view)
        frozen = ex.blob(bundle)
        self.assertEqual(ex.blob(ex.export(args)), frozen)
        lines = list(pages(bundle, frozen, view["notes"], limit=540))
        self.assertGreater(len(lines), 1)
        recovered = []
        for line in lines:
            self.assertLessEqual(len(line.encode()), 540)
            page = json.loads(line)
            self.assertEqual(page["sha256"], hashlib.sha256(frozen).hexdigest())
            self.assertEqual(page["start"], len(recovered))
            recovered.extend(page["rows"])
        entries = bundle["layers"][0]["entries"]
        self.assertEqual(len(entries), len(recovered))
        for row, entry in zip(recovered, entries):
            self.assertEqual(row[2], entry["check"]["value"] if "check" in entry else entry["value"])
            source = entry["source"]
            path, key = source["ref"].removeprefix("catalogue:").split("#")
            data = (ex.ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), source["sha256"])
            self.assertIn(key, {e["id"] for e in json.loads(data)["entries"]})
        with self.assertRaises(ValueError):
            list(pages(bundle, frozen, {}, limit=20))
        self.assertEqual(len(list(pages(bundle, frozen, {}, limit=1, measure=lambda line: 1))), 1)

    def test_deferred(self):
        bundle = ex.export(selection())
        entry = bundle["layers"][0]["entries"][0]
        entry.update(revealed_in={"unit": "chapter-9"}, check={"value": "hidden-name"})
        data = "".join(pages(bundle, ex.blob(bundle), {entry["id"]: "hidden-name"}))
        self.assertNotIn("hidden-name", data)
        self.assertIn("deferred", data)

    @unittest.skipUnless(sdk, "Requires the SAID SDK")
    def test_real_briefing(self):
        for b, w in (("stasis", "bone-totem"), ("batman-arkham", "batman-arkham-knight"),
                     ("dragon-ball", "xv2-future-two"), ("fable", "fable-anniversary")):
            with self.subTest(work=w):
                args = selection(b, w)
                bundle = ex.export(args)
                resolved = packet(bundle)
                self.assertFalse(resolved["uncertain"])
                self.assertEqual([e["id"] for e in resolved["entries"]], args.term + args.fact)
                self.assertLess(len("".join(pages(bundle, ex.blob(bundle), {}))), len(compact(resolved)))
                bundle["profile"]["production"]["franchises"] = ["other-franchise"]
                self.assertFalse(packet(bundle)["entries"])


if __name__ == "__main__":
    unittest.main()
