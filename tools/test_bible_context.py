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


def packet(bundle, locale="de-DE"):
    row = {"id": "test-line", "source": "You?"}
    content = sdk._normalized(bundle, [row["id"]])
    config = {"target_locale": locale, "source_locale": "en-US",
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
    def test_manifest_samples_resolve_to_one_depot_and_safe_relative_files(self):
        from datetime import date

        checked = set()
        for path in sorted((ex.ROOT / "games" / "titles").glob("*/profile.json")):
            doc = json.loads(path.read_bytes())
            resources = (doc.get("assets") or {}).get("resources") or {}
            evidence = resources.get("evidence") or {}
            if "manifest_id" not in evidence:
                continue
            with self.subTest(profile=path.parent.name):
                checked.add(path.parent.name)
                depot = evidence["depot_id"]
                self.assertRegex(depot, r"^[1-9][0-9]*\Z")
                self.assertRegex(evidence["manifest_id"], r"^[1-9][0-9]*\Z")
                stamp = evidence["manifest_date_utc"]
                self.assertEqual(date.fromisoformat(stamp).isoformat(), stamp)
                refs = doc.get("source_references", []) + doc.get("evidence", {}).get("sources", [])
                urls = {ref["url"] for ref in refs
                        if ref.get("id", ref.get("ref")) == evidence["source"]}
                self.assertEqual(urls, {f"https://steamdb.info/depot/{depot}/"})
                seen = set()
                self.assertTrue(resources["containers"])
                for container in resources["containers"]:
                    self.assertTrue(container["paths"])
                    for name in container["paths"]:
                        self.assertFalse({"", ".", ".."}.intersection(name.split("/")), name)
                        self.assertNotRegex(name, r'[\\:\x00-\x1f*?"<>|]')
                        self.assertEqual(Path(name).suffix.lower(), "." + container["format"])
                        self.assertNotIn(name.casefold(), seen)
                        seen.add(name.casefold())
        self.assertTrue({"inscryption-pc", "dead-space-2023-pc", "remnant-ii-pc"} <= checked)

    def test_frostbite_locale_indexes_are_not_voice_language_lists(self):
        def files(title):
            path = ex.ROOT / "games" / "titles" / title / "profile.json"
            groups = json.loads(path.read_bytes())["assets"]["resources"]["containers"]
            paths = [p for c in groups for p in c["paths"]]
            self.assertEqual(len(set(paths)), len(paths))
            return set(paths)

        bf = files("battlefield-1-pc")
        for mount in ("Data", "Patch"):
            sb = {p[:-3] for p in bf if p.startswith(mount + "/Win32/loc/") and p.endswith(".sb")}
            toc = {p[:-4] for p in bf if p.startswith(mount + "/Win32/loc/") and p.endswith(".toc")}
            self.assertEqual(sb, toc)
            self.assertIn(mount + "/Win32/loc/es-mx", toc)
        dead = files("dead-space-2023-pc")
        self.assertIn("Data/Win32/loctext/mx.toc", dead)
        self.assertNotIn("Data/Win32/loc/mx.toc", dead)
        veilguard = files("dragon-age-the-veilguard-pc")
        for group in ("loctext", "gameloctext"):
            self.assertIn("Data/Win32/" + group + "/de.toc", veilguard)
        nfs = files("need-for-speed-unbound-pc")
        self.assertIn("Data/Win32/configurations/defaultinstallpackage/en/loc/de.toc", nfs)
        self.assertFalse(any("/de/cas_" in name for name in nfs))

    def test_external_english_dialogue_and_interface_paths_are_distinct(self):
        path = ex.ROOT / "games" / "titles" / "firewatch-pc" / "profile.json"
        doc = json.loads(path.read_bytes())
        text, = doc["assets"]["text"]["containers"]
        dialogue, = doc["assets"]["subtitles"]["containers"]
        self.assertEqual(text["paths"], ["en_us/localization.en_us"])
        self.assertTrue(set(text["paths"]).isdisjoint(dialogue["paths"]))
        self.assertIn("en_us/Delilah Tower - Dialog - Day 79.en_us", dialogue["paths"])
        for item in (text, dialogue):
            self.assertEqual((item["format"], item["encoding"], item["locale"]),
                             ("json", "UTF-8", "en-US"))
            self.assertIn("fw-en-source", item["evidence"]["source_refs"])
            for name in item["paths"]:
                self.assertTrue(name.startswith("en_us/") and name.endswith(".en_us"))
                self.assertNotIn(name, doc["build_identity"].get("required_relative_paths", []))

    def test_unity_depot_location_does_not_confirm_dialogue_contents(self):
        root = ex.ROOT / "games" / "titles"
        disco = json.loads((root / "disco-elysium-pc" / "profile.json").read_bytes())
        sub = disco["assets"]["subtitles"]
        bundle, = sub["containers"]
        self.assertEqual(bundle["evidence"]["confidence"], "community_reported")
        self.assertEqual(bundle["archive_format"], "bundle")
        self.assertTrue(bundle["paths"][0].startswith(sub["reported_path_pattern"].split("*")[0]))
        knight = json.loads((root / "hollow-knight-steam-windows" / "profile.json").read_bytes())
        sheets, = knight["assets"]["text"]["containers"]
        self.assertEqual(sheets["evidence"]["confidence"], "community_reported")
        self.assertEqual(sheets["paths"], ["hollow_knight_Data/resources.assets"])
        self.assertIn("EN_UI", sheets["reported_object_names"])
        self.assertNotIn("containers", knight["assets"]["subtitles"])

    def test_empty_sound_placeholder_is_not_a_payload_example(self):
        path = ex.ROOT / "games" / "titles" / "watch-dogs-legion-pc" / "profile.json"
        sample = json.loads(path.read_bytes())["assets"]["resources"]
        self.assertEqual(sample["evidence"]["manifest_id"], "861626495949591325")
        for fmt in ("dat", "fat"):
            group, = (c for c in sample["containers"] if c["format"] == fmt)
            self.assertNotIn(f"data_win64/sound_english.{fmt}", group["paths"])
            self.assertIn(f"data_win64/worlds/london/london_sound_english.{fmt}", group["paths"])

    def test_component_paths_do_not_flow_into_console_editions(self):
        for title, expected in (
            ("crysis-remastered-trilogy-pc", {
                "crysis-remastered": "Game/Localized/english.pak",
                "crysis-2-remastered": "GameCrysis2/localized/english.pak",
                "crysis-3-remastered": "Localization/English.pak",
            }),
            ("gears-of-war-ultimate-edition-pc", {"windows-10": "Wargame/Movies/SplashScreen.bik"}),
        ):
            doc = json.loads((ex.ROOT / "games" / "titles" / title / "profile.json").read_bytes())
            self.assertNotIn("resources", doc.get("assets", {}))
            found = {}
            for ed in doc["editions"]:
                item = ed["differences"].get("assets", {}).get("resources")
                if item:
                    found[ed["id"]] = [p for c in item["containers"] for p in c["paths"]]
            self.assertEqual(set(found), set(expected))
            for key, path in expected.items():
                self.assertEqual([k for k, paths in found.items() if path in paths], [key])

    def test_community_paths_do_not_enable_writes_or_become_required_files(self):
        root = ex.ROOT / "games" / "titles"
        disc = json.loads((root / "mega-man-legends-en-retail" / "profile.json").read_bytes())
        self.assertIs(disc["write_enabled"], False)
        self.assertIs(disc["build_identity"]["regional_build_verified"], False)
        game = json.loads((root / "phantom-blade-zero-pc" / "profile.json").read_bytes())
        text = game["assets"]["text"]
        self.assertEqual(text["evidence"]["confidence"], "community_reported")
        member, = text["containers"]
        self.assertEqual(member["member_format"], "locres")
        self.assertNotIn("paths", member)
        self.assertTrue(set(member["virtual_paths"]).isdisjoint(
            game["build_identity"]["required_relative_paths"]))

    def test_depot_resources_are_scoped_to_the_title_and_manifest(self):
        for title, depot, manifest, folder in (
            ("inscryption-pc", "1092791", "7643223640022802336", "Inscryption_Data"),
            ("valheim-pc", "892972", "3324649599283461651", "valheim_Data"),
        ):
            with self.subTest(title=title):
                path = ex.ROOT / "games" / "titles" / title / "profile.json"
                doc = json.loads(path.read_bytes())
                resources = doc["assets"]["resources"]
                evidence = resources["evidence"]
                self.assertEqual(evidence["depot_id"], depot)
                self.assertEqual(evidence["manifest_id"], manifest)
                self.assertEqual(evidence["confidence"], "documented_unverified")
                sources = {s["id"]: s["url"] for s in doc["source_references"]}
                self.assertEqual(sources[evidence["source"]], f"https://steamdb.info/depot/{depot}/")
                self.assertIn({"format": "assets", "paths": [f"{folder}/resources.assets"]},
                              resources["containers"])

    def test_depot_resources_preserve_mount_and_container_boundaries(self):
        for title, stem, formats in (
            ("star-wars-battlefront-ii-2017-pc", "Data/Win32/installation/frontend/cas_01", ("cas",)),
            ("star-wars-battlefront-ii-2017-pc", "Patch/Win32/installation/frontend/cas_01", ("cas",)),
            ("remnant-ii-pc", "Remnant2/Content/Paks/pakchunk0-Windows", ("pak", "ucas", "utoc")),
            ("life-is-strange-double-exposure-pc", "Chronos/Content/Paks/pakchunk0-Windows",
             ("pak", "ucas", "utoc")),
        ):
            with self.subTest(title=title, stem=stem):
                path = ex.ROOT / "games" / "titles" / title / "profile.json"
                resources = json.loads(path.read_bytes())["assets"]["resources"]
                pairs = [(c["format"], p) for c in resources["containers"] for p in c["paths"]]
                self.assertEqual(len(set(pairs)), len(pairs))
                for fmt in formats:
                    self.assertIn((fmt, f"{stem}.{fmt}"), pairs)
                for fmt, name in pairs:
                    self.assertTrue(name.endswith("." + fmt))
                    self.assertNotIn("CrashReportClient", name)
                    self.assertNotIn("..", name.split("/"))

    def test_outcast_strip_members_keep_archive_identity(self):
        titles = ex.ROOT / "games" / "titles"
        assets = json.loads((titles / "jedi-outcast-pc/profile.json").read_bytes())["assets"]
        self.assertEqual(assets["resources"]["evidence"]["manifest_id"], "6878562535791838673")
        tables = {}
        for group in assets["text"]["containers"]:
            archive, = group["paths"]
            self.assertIn(archive, assets["resources"]["containers"][0]["paths"])
            self.assertNotIn(archive, tables)
            self.assertEqual(group["format"], "sp")
            members = group["member_paths"]
            self.assertEqual(members, sorted(set(members)))
            for member in members:
                self.assertRegex(member, r"^strip/[A-Za-z0-9_-]+\.sp\Z")
            tables[archive] = set(members)
        self.assertEqual({name: len(paths) for name, paths in tables.items()},
                         {"GameData/base/assets1.pk3": 30, "GameData/base/assets2.pk3": 32})
        shared = set.intersection(*tables.values())
        self.assertEqual(len(shared), 25)
        self.assertIn("strip/artus_mine.sp", shared)
        academy = json.loads((titles / "jedi-academy-pc/profile.json").read_bytes())
        self.assertNotIn("strip/artus_mine.sp", json.dumps(academy["assets"]))

    def test_unity_companions_belong_to_the_sampled_manifest(self):
        titles = ex.ROOT / "games" / "titles"
        with_media = {"disco-elysium-pc", "inscryption-pc", "kentucky-route-zero-pc", "rust-pc"}
        for title in sorted(with_media | {"beat-saber-pc", "fall-guys-pc",
                                         "hollow-knight-steam-windows", "valheim-pc"}):
            with self.subTest(title=title):
                doc = json.loads((titles / title / "profile.json").read_bytes())
                groups = doc["assets"]["resources"]["containers"]
                paths = {g["format"]: g["paths"] for g in groups}
                main, = paths["assets"]
                self.assertEqual(paths["ress"], [main + ".resS"])
                if title in with_media:
                    self.assertEqual(paths["resource"], [main.removesuffix(".assets") + ".resource"])
        ox = json.loads((titles / "oxenfree-pc/profile.json").read_bytes())["assets"]["resources"]
        if ox["evidence"]["manifest_id"] == "1977046335184630494":
            self.assertNotIn("OXENFREE_Data/resources.assets.resS", json.dumps(ox["containers"]))

    def test_iostore_samples_have_matching_stems_and_game_package_roots(self):
        for title, root, size in (
            ("until-dawn-2024-pc", "Windows/Bates", 2),
            ("life-is-strange-double-exposure-pc", "Chronos", 3),
            ("remnant-ii-pc", "Remnant2", 3),
            ("black-myth-wukong-pc", "b1", 0),
            ("wuchang-fallen-feathers-pc", "Project_Plague", 0),
        ):
            with self.subTest(title=title):
                file = ex.ROOT / "games" / "titles" / title / "profile.json"
                groups = json.loads(file.read_bytes())["assets"]["resources"]["containers"]
                stems = {}
                for group in groups:
                    fmt = group["format"]
                    for path in group["paths"]:
                        self.assertTrue(path.startswith(root + "/Content/Paks/"))
                        stems.setdefault(fmt, set()).add(path.removesuffix("." + fmt))
                self.assertEqual(stems.get("utoc", set()), stems.get("ucas", set()))
                self.assertEqual(len(stems.get("utoc", set())), size)
                if size:
                    self.assertIn(root + "/Content/Paks/global", stems["utoc"])
                else:
                    self.assertGreaterEqual(len(stems["pak"]), 2)

    def test_battlefield_v_catalog_samples_keep_their_installation_folder(self):
        path = ex.ROOT / "games" / "titles" / "battlefield-v-pc" / "profile.json"
        groups = json.loads(path.read_bytes())["assets"]["resources"]["containers"]
        paths = {group["format"]: set(group["paths"]) for group in groups}
        self.assertEqual(len(paths["cat"]), 7)
        self.assertEqual(paths["cas"], {p.removesuffix("cas.cat") + "cas_01.cas"
                                       for p in paths["cat"]})

    def test_enhanced_talk_tables_do_not_flow_into_the_original_release(self):
        for title, depot, female in (("baldurs-gate-pc", "228284", "dialogF.tlk"),
                                     ("icewind-dale-pc", "321804", "dialogf.tlk")):
            with self.subTest(title=title):
                path = ex.ROOT / "games" / "titles" / title / "profile.json"
                doc = json.loads(path.read_bytes())
                editions = {e["id"]: e["differences"] for e in doc["editions"]}
                self.assertNotIn("resources", doc.get("assets", {}))
                self.assertNotIn("resources", editions["original"]["assets"])
                sample = editions["enhanced-edition"]["assets"]["resources"]
                evidence = sample["evidence"]
                self.assertEqual(evidence["depot_id"], depot)
                self.assertEqual(evidence["confidence"], "documented_unverified")
                urls = [ref["url"] for ref in doc["source_references"]
                        if ref["id"] == evidence["source"]]
                self.assertEqual(urls, [f"https://steamdb.info/depot/{depot}/"])
                group, = sample["containers"]
                self.assertEqual(group["format"], "tlk")
                self.assertIn("lang/de_DE/dialog.tlk", group["paths"])
                self.assertIn("lang/de_DE/" + female, group["paths"])
                for name in group["paths"]:
                    self.assertRegex(name, r"^lang/[a-z]{2}_[A-Z]{2}/dialog[fF]?\.tlk\Z")

    def test_windows_edition_shared_files_are_not_a_retail_signature(self):
        path = ex.ROOT / "games" / "titles" / "final-fantasy-xv-pc" / "profile.json"
        doc = json.loads(path.read_bytes())
        identity = doc["build_identity"]
        self.assertNotIn("required_relative_paths", identity)
        self.assertIn({"source": "steam-app-id", "value": "637650"}, identity["version_markers"])
        files = doc["resource_files"]["paths"]
        self.assertIn("ffxv_s.exe", files)
        self.assertIn("datas/autoexternal.earc", files)
        item, = doc["assets"]["text"]["containers"]
        self.assertEqual(item["paths"], ["datas/common/fontandmessage.earc"])
        self.assertEqual(item["evidence"]["confidence"], "community_reported")
        self.assertNotIn("ff15Dep", item["evidence"]["source_refs"])
        self.assertNotIn("subtitles", doc["assets"])
        self.assertNotIn("paths", doc["assets"]["audio_voice"])
        self.assertNotIn(item["paths"][0], files)

    def test_translation_sample_separates_script_dialogue_and_timing(self):
        path = ex.ROOT / "games" / "titles" / "the-question-renpy-sample" / "profile.json"
        doc = json.loads(path.read_bytes())
        self.assertEqual(doc["title"]["distribution"], "source")
        self.assertNotIn("build_identity", doc)
        self.assertNotIn("subtitles", doc["assets"])
        self.assertEqual(doc["inherits"], ["engine:renpy"])
        text = doc["assets"]["text"]
        self.assertEqual(len(text["paths"]), 12)
        self.assertIn("game/tl/danish/script.rpy", text["paths"])
        self.assertIn("game/tl/czech/script.rpy", text["paths"])
        self.assertIn("game/tl/schinese/script.rpy", text["paths"])
        self.assertIn("game/tl/tchinese/script.rpy", text["paths"])
        self.assertEqual(len(set(text["paths"])), 12)
        self.assertEqual(doc["resource_files"]["paths"], ["game/script.rpy"])
        self.assertTrue(all(p.startswith("game/tl/") and p.endswith("/script.rpy")
                            for p in text["paths"]))

    def test_creation_depot_samples_keep_scope_and_spelling(self):
        def samples(title):
            path = ex.ROOT / "games" / "titles" / title / "profile.json"
            doc = json.loads(path.read_bytes())
            refs = {r["id"]: r for r in doc["source_references"]}
            groups = doc["assets"]["resources"]["depot_samples"]
            for group in groups:
                ref, = group["evidence"]["sources"]
                self.assertEqual(refs[ref]["url"], f"https://steamdb.info/depot/{group['depot']}/")
                self.assertRegex(refs[ref]["revision"], r"^manifest-[0-9]+$")
                self.assertEqual(len(group["paths"]), len(set(group["paths"])))
            return doc, {g["depot"]: g for g in groups}

        classic, sk = samples("skyrim-classic-steam")
        self.assertEqual(classic["build_identity"]["required_relative_paths"],
                         ["TESV.exe", "Data/Skyrim.esm"])
        self.assertEqual(sum(p.startswith("Data/Strings/") for g in sk.values() for p in g["paths"]), 72)
        for depot in (72858, 72859, 72861):
            self.assertIn("Data/Strings/Skyrim_English.STRINGS", sk[depot]["paths"])
        self.assertIn("Data/Strings/skyrim_Japanese.STRINGS", sk[72861]["paths"])
        special, se = samples("skyrim-special-edition-steam")
        self.assertIn("Data/skyrim - voices_ja0.bsa", se[544861]["paths"])
        self.assertNotIn("zh-Hant", special["locales"]["voice"])
        self.assertEqual(se[544860]["paths"], ["Skyrim_Default.ini"])

        fallout, fo = samples("fallout-4-pc")
        self.assertEqual({i for i, g in fo.items() if "Data/Fallout4 - Voices.ba2" in g["paths"]},
                         {377164, 393880, 393881, 393882, 393883})
        self.assertEqual(len(fallout["locales"]["voice"]), 6)
        _, sf = samples("starfield-pc")
        self.assertEqual(sf[1716746]["paths"], sf[1716747]["paths"])
        self.assertNotEqual(sf[1716746]["depot_label"], sf[1716747]["depot_label"])

    def test_bedrock_sample_catalog_paths_do_not_merge_variants(self):
        path = ex.ROOT / "games" / "titles" / "minecraft-bedrock-samples" / "profile.json"
        doc = json.loads(path.read_bytes())
        self.assertEqual(doc["title"]["distribution"], "source")
        self.assertNotIn("build_identity", doc)
        sample = doc["assets"]["subtitles"]
        self.assertEqual(sample["event_bindings"]["paths"], ["resource_pack/sounds/sound_definitions.json"])
        self.assertEqual(len(set(sample["paths"])), 29)
        for tag in ("es_ES", "es_MX", "fr_FR", "fr_CA", "en_US", "en_GB", "pt_PT", "pt_BR", "zh_CN", "zh_TW"):
            self.assertIn(f"resource_pack/texts/{tag}.lang", sample["paths"])
        self.assertEqual(sample["index_paths"], ["resource_pack/texts/languages.json"])

    def test_ff_pc_supplement_routes_files_by_directory_and_edition(self):
        def read(name):
            path = ex.ROOT / "games" / "titles" / (name + "-pc") / "profile.json"
            return json.loads(path.read_bytes())["assets"]

        captions = read("final-fantasy-type-0-hd")["subtitles"]["paths"]
        base = {p[:-4] for p in captions if "_" not in p.rsplit("/", 1)[-1]}
        self.assertEqual(len(base), 11)
        self.assertTrue(all(p.startswith("WIN/JP/movie/subtitle/") for p in captions))
        self.assertEqual(set(captions), {p + tail + ".bin" for p in base for tail in
                                         ("", "_CH", "_CK", "_DE", "_FR", "_IT", "_JP", "_KO", "_SP", "_US")})
        for name, count in (("crisis-core-final-fantasy-vii-reunion", 9),
                            ("final-fantasy-vii-rebirth", 51)):
            pairs, side = read(name)["resources"]["containers"]
            self.assertEqual(len(pairs["index_paths"]), count)
            self.assertEqual(sorted(pairs["index_paths"]), sorted(p[:-4] + "utoc" for p in pairs["paths"]))
            self.assertEqual(len(side["paths"]), count - 1)

        sound = read("final-fantasy-vii-ever-crisis")
        self.assertNotIn("subtitles", sound)
        self.assertEqual([len(c["paths"]) for c in sound["resources"]["containers"]], [4, 2])
        args = options("final-fantasy", "ff-vii-ever-crisis", "en")
        args.find, args.edition, args.steam_app = "voice", "edition:ff-vii-ever-crisis:steam", "2484110"
        args.all_locales = args.voice_details = True
        rows = ex.export(args)
        self.assertEqual({r[2] for r in rows}, {"en", "ja-JP"})
        self.assertTrue(all(r[3] == "absent" and set(r[4]["tracks"]) == {"interface", "subtitles"}
                            for r in rows))
        args.steam_app = "2909400"
        self.assertFalse(ex.export(args))

    def test_veloren_event_captions_have_source_scope(self):
        path = ex.ROOT / "games" / "titles" / "veloren-source" / "profile.json"
        doc = json.loads(path.read_bytes())
        self.assertEqual(doc["title"]["distribution"], "source")
        self.assertNotIn("build_identity", doc)
        captions = doc["assets"]["subtitles"]
        self.assertEqual(captions["event_bindings"]["format"], "RON")
        self.assertEqual(captions["path_patterns"], ["assets/voxygen/i18n/*/hud/subtitles.ftl"])
        coverage = captions["coverage"]
        self.assertEqual(coverage["catalog_files"] - coverage["empty_catalogs"], 21)
        self.assertEqual(coverage["distinct_event_keys"] - coverage["matched_keys"], 8)
        self.assertEqual(coverage["reference_keys"] - coverage["matched_keys"], 4)
        self.assertEqual(coverage["complete_catalog_ids"], ["cs", "en", "fr"])

    def test_amnesia_and_soma_keep_store_tracks_distinct_from_files(self):
        for work, game, app, count, maps in (
                ("dark-descent", "amnesia-the-dark-descent", "57300", 7, 0),
                ("machine-for-pigs", "amnesia-a-machine-for-pigs", "239200", 10, 0),
                ("soma", "soma", "282140", 8, 0),
                ("amnesia-rebirth", "amnesia-rebirth", "999220", 8, 30),
                ("amnesia-bunker", "amnesia-the-bunker", "1944430", 8, 7)):
            args = options("soma" if work == "soma" else "amnesia", work, "de-DE")
            args.find, args.edition, args.steam_app = "voice", work + "-steam", app
            args.voice_details = args.all_locales = True
            rows = ex.export(args)
            self.assertEqual(len(rows), count)
            self.assertEqual(len({r[2] for r in rows}), count)
            self.assertEqual([r[2] for r in rows if r[3] == "present"], ["en"])
            self.assertTrue(all({"interface", "subtitles"} <= set(r[4]["tracks"]) for r in rows))
            self.assertEqual(any(r[2] == "pt-BR" for r in rows), app != "57300")
            path = ex.ROOT / "games" / "titles" / (game + "-pc") / "profile.json"
            doc = json.loads(path.read_bytes())
            assets = doc["assets"]["resources"]
            groups = {c["role"]: c["paths"] for c in assets["containers"]}
            self.assertIn("config/lang_main/brazilian_portuguese.lang", groups["main"])
            self.assertEqual(len(groups["base"]), len(groups["main"]))
            self.assertEqual(len(groups.get("ptest", [])), 8 if app == "57300" else 0)
            self.assertEqual(len(assets.get("map_files", {}).get("paths", [])), maps)
            args.steam_app = "1"
            self.assertFalse(ex.export(args))

    def test_ff_online_edition_identifiers_and_virtual_members(self):
        def read(slug, apps):
            path = ex.ROOT / "games" / "titles" / slug / "profile.json"
            doc = json.loads(path.read_bytes())
            self.assertNotIn("version_markers", doc["build_identity"])
            self.assertEqual(doc["mod_injection"]["strategy"], "not_recommended")
            self.assertEqual({m["value"] for e in doc["editions"] for m in
                              e["differences"]["build_identity"]["version_markers"]
                              if m["source"] == "steam-app-id"}, apps)
            return doc

        xi = read("final-fantasy-xi-seekers-edition-pc", {"230330", "230350"})
        xiv = read("final-fantasy-xiv-online-pc", {"39210", "312060"})
        rom = xi["assets"]["resources"]["containers"][0]
        self.assertEqual(rom["index_paths"], ["SquareEnix/FINAL FANTASY XI/FTABLE.DAT"])
        self.assertTrue(all("/ROM/" in p for p in rom["paths"]))
        self.assertNotIn("subtitles", xi["assets"])
        bootstrap = set(xiv["resource_files"]["paths"])
        files = set(xiv["build_identity"]["required_relative_paths"])
        sheets = xiv["assets"]["resources"]
        pack = sheets["containers"][0]
        self.assertEqual(files - bootstrap, {"game/sqpack/ffxiv/0a0000.win32.dat0"})
        self.assertEqual(pack["index_requirement"], "any_one")
        self.assertEqual({p.split(".")[-1] for p in pack["index_paths"]}, {"index", "index2"})
        self.assertTrue(all(p.startswith("exd/") and p not in files
                            for p in sheets["archive_members"]["examples"]))

    def test_ff_xiii_depots_separate_movie_names_and_patches(self):
        def read(slug):
            path = ex.ROOT / "games" / "titles" / slug / "profile.json"
            doc = json.loads(path.read_bytes())
            self.assertEqual(len(doc["build_identity"]["required_relative_paths"]), 2)
            return {e["id"]: e["differences"] for e in doc["editions"]}

        first = read("final-fantasy-xiii-pc")
        second = read("final-fantasy-xiii-2-pc")
        last = read("lightning-returns-final-fantasy-xiii-pc")
        for edition, count in (("steam-jck", 1), ("steam-ne", 2)):
            clips = first[edition]["assets"]["video_with_audio"]
            self.assertEqual(len(clips["containers"][0]["paths"]), count)
            self.assertEqual(clips["small_entries"]["size_bytes"], 16)
            self.assertTrue(set(clips["small_entries"]["paths"]).isdisjoint(clips["containers"][0]["paths"]))
            paths = second[edition]["resource_files"]["paths"]
            self.assertEqual(sum("/udp/" in p for p in paths), 4 * count)
        self.assertIn("weiss_data/sys/white_img.win32.bin", last["steam-japan"]["resource_files"]["paths"])
        self.assertNotIn("weiss_data/sys/white_img.win32.bin", last["steam-ww"]["resource_files"]["paths"])

    def test_ff_pc_archives_remain_bound_to_each_release(self):
        def read(name):
            path = ex.ROOT / "games" / "titles" / ("final-fantasy-" + name + "-pc") / "profile.json"
            return json.loads(path.read_bytes())

        editions = {e["id"]: e["differences"] for e in read("vii")["editions"]}
        old = editions["steam-2013"]
        archives = {r["locale"]: r["paths"][0] for r in old["assets"]["text"]["containers"] if r["format"] == "lgp"}
        self.assertEqual(archives["fr"], "data/field/fflevel.lgp")
        self.assertEqual(archives["de"], "data/field/gflevel.lgp")
        self.assertEqual(old["build_identity"]["locale_depot_refs"]["es-ES"], 39146)
        recent = read("vii-2026")["assets"]["text"]["containers"][0]["paths"]
        self.assertIn("ff7/workingdir/data/field/jfleve.lgp", recent)
        self.assertTrue(set(archives.values()).isdisjoint(recent))
        groups = read("viii")["assets"]["text"]["containers"]
        self.assertEqual(len(groups), 5)
        for group in groups:
            files = group["paths"]
            self.assertEqual({name.rsplit(".", 1)[1] for name in files}, {"fi", "fl", "fs"})
            self.assertTrue(all("/lang-" + group["locale"][:2] + "/field." in name for name in files))
        self.assertIn("main.zzz", read("viii-remastered")["build_identity"]["required_relative_paths"])
        self.assertNotIn("main.zzz", read("viii")["build_identity"]["required_relative_paths"])
        archive = read("ix")["assets"]["text"]["containers"][0]
        self.assertEqual(set(archive["paths"]), {"x64/FF9_Data/resources.assets", "x86/FF9_Data/resources.assets"})
        self.assertEqual(archive["format"], "mes")

    def test_pixel_remasters_identify_titles_by_two_stable_files(self):
        titles = ex.ROOT / "games" / "titles"
        seen = set()
        for number in ("i", "ii", "iii", "iv", "v", "vi"):
            path = titles / ("final-fantasy-" + number + "-pixel-remaster-pc") / "profile.json"
            doc = json.loads(path.read_bytes())
            program, catalog = doc["build_identity"]["required_relative_paths"]
            self.assertTrue(program.endswith(".exe"))
            prefix = program[:-4] + "_Data/StreamingAssets/aa/"
            self.assertEqual(catalog, prefix + "catalog.json")
            self.assertNotIn(program.casefold(), seen)
            seen.add(program.casefold())
            text = doc["assets"]["text"]
            self.assertEqual(text["addressables"]["catalog"], catalog)
            shared, main = text["containers"][0]["paths"]
            self.assertTrue(shared.startswith(prefix + "StandaloneWindows64/common_message_assets_all_"))
            self.assertTrue(main.startswith(prefix + "StandaloneWindows64/message_assets_all_"))
            self.assertNotIn(main, doc["build_identity"]["required_relative_paths"])

    def test_inventory_keeps_depot_roots_and_unpaired_files_distinct(self):
        def inventory(name):
            path = ex.ROOT / "games" / "titles" / name / "profile.json"
            doc = json.loads(path.read_bytes())
            refs = doc["source_references"]
            by_id = {r["id"]: r for r in refs if "id" in r}
            self.assertEqual(len(by_id), sum("id" in r for r in refs))
            data = doc["assets"]["subtitles"]["file_inventory"]
            for key in data["evidence"]["source_refs"]:
                self.assertTrue(by_id[key]["revision"].startswith("manifest-"))
            return data

        portal = inventory("portal-pc")
        half_life = inventory("half-life-2")
        coop = inventory("left-4-dead-2-pc")
        self.assertIn("hl2/resource/closecaption", portal["stems"])
        self.assertIn("portal/resource/closecaption", portal["stems"])
        self.assertIn("lostcoast/resource/closecaption", half_life["stems"])
        self.assertNotIn("lostcoast/resource/closecaption", portal["stems"])
        self.assertEqual(portal["additional_text_files"], ["portal/resource/portal_closecaption_tchinese.txt"])
        self.assertEqual(portal["shared_filename_suffixes"], half_life["shared_filename_suffixes"])
        self.assertEqual(coop["extensions"], ["dat"])
        self.assertIn("vietnamese", coop["shared_filename_suffixes"])
        self.assertNotIn("vietnamese", portal["shared_filename_suffixes"])

    def test_gears_catalogue_preserves_translated_editions_and_distinct_media(self):
        from repository import work_search_record

        def record(slug):
            path = ex.ROOT / "bibles" / "gears-of-war" / "works" / ("gears-" + slug + ".json")
            return work_search_record(json.loads(path.read_bytes())["work"], {})

        prequel = record("ascendance")
        self.assertIn("Abstammung", prequel["aliases"])
        self.assertEqual(prequel["editions"]["gears-ascendance-de-2020"], "Gears of war: Abstammung")
        self.assertEqual(prequel["year"], 2019)
        self.assertNotIn("Abstammung", record("bloodlines").get("aliases", []))
        self.assertIn("Jacintos Erben", record("jacintos-remnant")["aliases"])
        comic = record("comic-am-abgrund")
        self.assertEqual((comic["medium"], comic["title"]), ("comic", "Am Abgrund"))
        self.assertNotIn("year", comic)
        self.assertEqual(comic["editions"]["gears-comic-am-abgrund-de-2009"], "Am Abgrund")

    def test_warhammer_steam_achievement_scope_excludes_linux(self):
        for work, tag, expected in (
                ("total-war-warhammer", "364360-achievement-achievement-beat-ca-staff",
                 "Allein gegen die großen Verpester"),
                ("total-war-warhammer-2", "594570-achievement-wh2-achievements-battle-kills-200", "Eroberer"),
                ("total-war-warhammer-3", "1142710-achievement-wh3-achievement-battle-multiplayer-1",
                 "Würdige Gegenwehr")):
            args = options("warhammer", work, "de-DE")
            args.edition = work + "-steam"
            args.find = "steam-" + tag
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[3], expected)
            self.assertEqual(row[-1][0]["surface"], "published_game_achievement")
            args.edition = work + "-linux"
            self.assertFalse(list(ex.export(args)))

    def test_e_day_achievement_matches_language_variant(self):
        for locale, expected in (("pt-PT", "Estou ao rubro"), ("pt-BR", "Tô Pilhado"),
                                 ("sv", "Jag är helt uppskruvad")):
            args = options("gears-of-war", "e-day", locale)
            args.edition = "e-day-steam"
            args.find = "steam-3010850-achievement-amped-up"
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[3], expected)
            self.assertEqual(row[-1][0]["surface"], "published_game_achievement")

    def test_arabic_interface_does_not_imply_a_dub_or_achievement_name(self):
        args = options("gears-of-war", "e-day", "ar")
        args.edition = "e-day-steam"
        args.steam_app = "3010850"
        args.find = "voice"
        args.voice_details = True
        row, = ex.export(args)
        self.assertEqual(row[3], "absent")
        self.assertEqual(set(row[4]["tracks"]), {"interface", "subtitles"})
        args.voice_details = False
        args.find = "steam-3010850-achievement-amped-up"
        self.assertFalse(ex.export(args))

    def test_description_listing_does_not_imply_a_standard_dub(self):
        args = options("castlevania", "nocturne-series", "es-419")
        args.edition = "nocturne-series-netflix-de"
        args.listed_tracks = True
        args.localization_line = None
        row, = ex.export(args)
        self.assertEqual(row[3], ["audio_description"])
        args.edition = "nocturne-series-netflix-fr"
        row, = ex.export(args)
        self.assertEqual(row[3], ["subtitles", "audio_description"])
        args.work = "nocturne-s1"
        with self.assertRaises(ValueError):
            ex.export(args)

    def test_reject_contradictory_description_listings(self):
        listing = dict(id="sample", platform="Netflix", evidence_surface="public_track_list",
                       source={"url": "https://www.netflix.com/de/title/81436901"},
                       status="confirmed", evidence="source_backed", audio_languages=["en"])
        for tags in (["en"], ["es-419", "es-419"], ["invalid tag"], "es-419"):
            with self.assertRaises(ValueError):
                ex.listed_tracks({**listing, "separate_audio_description_locales": tags}, None)

    def test_castlevania_language_layer_matches_each_individual_entry(self):
        path = ex.ROOT / "bibles" / "castlevania" / "localization" / "de-DE" / "game-l10n.json"
        doc = json.loads(path.read_bytes())
        layer = doc["layer"]
        scope = layer["scope_defaults"]
        self.assertEqual(scope["locale"], "de-DE")
        self.assertEqual(scope["localization_line"], layer["id"])
        self.assertTrue(doc["entries"])
        for entry in doc["entries"]:
            self.assertEqual((entry["locale"], entry["localization_line"]),
                             (scope["locale"], scope["localization_line"]))

    def test_alternate_edition_source_key_still_requires_matching_product(self):
        scope = {"store": "steam", "store_app_id": "282530"}
        link = "https://store.steampowered.com/app/282530/?l=english"
        for key in ("sources_additional", "additional_sources", "sources"):
            self.assertTrue(ex.edition_matches_store({key: [{"url": link}]}, scope))
            upper = link.replace("store.steampowered.com", "STORE.STEAMPOWERED.COM")
            self.assertTrue(ex.edition_matches_store({key: [{"url": upper}]}, scope))
            for invalid in (link.replace("282530", "2825301"), link.replace("https:", "http:"),
                            link.replace(".com/", ".com.example/"), link.replace("https://", "https://user@")):
                self.assertFalse(ex.edition_matches_store({key: [{"url": invalid}]}, scope))
        self.assertFalse(ex.edition_matches_store({"sources_additional": {"url": link}}, scope))

    def test_collection_language_tables_stay_with_the_package(self):
        for slug, app, tracks in (
                ("anniversary-collection", "1018010", {"interface"}),
                ("advance-collection", "1552550", {"interface", "subtitles"}),
                ("dominus-collection", "2369900", {"interface", "subtitles"})):
            args = options("castlevania", slug, "ja-JP")
            args.edition = slug + "--steam"
            args.steam_app = app
            args.voice_details = True
            args.find = "voice"
            row, = ex.export(args)
            self.assertEqual(row[3], "absent")
            self.assertEqual(set(row[4]["tracks"]), tracks)
        member = options("castlevania", "dawn-of-sorrow", "de-DE")
        member.steam_app = "2369900"
        member.find = "voice"
        member.voice_details = True
        self.assertFalse(ex.export(member))

    def test_mirror_of_fate_pc_evidence_is_not_a_console_listing(self):
        args = options("castlevania", "mirror-of-fate", "de-DE")
        args.steam_app = "282530"
        args.edition = "mirror-of-fate--hd-pc"
        args.find = "voice"
        args.voice_details = True
        row, = ex.export(args)
        self.assertEqual(row[3], "absent")
        args.edition = "mirror-of-fate--hd-console"
        self.assertFalse(ex.export(args))

    def test_castlevania_regional_names_distinguish_editions(self):
        from repository import work_search_record

        def record(slug):
            path = ex.ROOT / "bibles" / "castlevania" / "works" / (slug + ".json")
            return work_search_record(json.loads(path.read_bytes())["work"], {})

        chronicles = record("castlevania-x68000")
        self.assertIn("Castlevania Chronicles", chronicles["aliases"])
        self.assertEqual(chronicles["editions"]["castlevania-x68000--chronicles"],
                         "Castlevania Chronicles")
        self.assertNotIn("Castlevania Chronicles", record("dracula-x-chronicles").get("aliases", []))
        self.assertIn("Castlevania The New Generation", record("bloodlines")["aliases"])
        self.assertIn("Castlevania Vampire's Kiss", record("dracula-x")["aliases"])
        self.assertIn("悪魔城ドラキュラ", record("haunted-castle")["aliases"])
        self.assertIn("悪魔城ドラキュラ", record("super-castlevania-iv")["aliases"])

    def test_offline_store_language_and_legacy_voice_remain_separate(self):
        args = options("dragon-quest", "dq-x-offline", "de-DE")
        args.edition = "dq-x-offline-steam"
        args.steam_app = "1358750"
        args.find = "voice"
        row, = ex.export(args)
        self.assertEqual(row[2:4], ["de-DE", "absent"])
        args.voice_details = True
        self.assertFalse(ex.export(args))
        args.locale = "en"
        self.assertFalse(ex.export(args))
        args.all_locales = True
        rows = ex.export(args)
        self.assertEqual({r[2]: r[3] for r in rows}, {
            "ja-JP": "present", "ko-KR": "absent", "zh-CN": "absent", "zh-TW": "absent",
        })
        self.assertEqual(len(rows), 4)

    def test_costume_store_listing_is_scoped_to_its_own_product(self):
        args = options("dragon-quest", "dq-vii-luminary-livery", "de-DE")
        args.edition = "dq-vii-luminary-livery-steam"
        args.steam_app = "3378680"
        args.find = "voice"
        args.voice_details = True
        row, = ex.export(args)
        self.assertEqual(set(row[4]["tracks"]), {"interface", "subtitles"})
        args.steam_app = "2499860"
        self.assertFalse(ex.export(args))

    def test_japanese_remake_edition_preserves_the_original_title_match(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "dragon-quest" / "works"
        original = json.loads((root / "dq-vii-jp.json").read_bytes())["work"]
        remake = json.loads((root / "dq-vii-3ds.json").read_bytes())["work"]
        row = work_search_record(remake, {})
        self.assertEqual(row["editions"]["dq-vii-3ds-jp"], original["title_ja"])
        self.assertNotIn(original["title_ja"], row.get("aliases", []))
        jp, = (ed for ed in remake["editions"] if ed["id"] == "dq-vii-3ds-jp")
        self.assertEqual((remake["year"], jp["release_date"]), (2016, "2013-02-07"))

    def test_edition_display_name_prefers_a_title_before_its_key(self):
        from repository import work_search_record

        work = {"title_en": "Example", "medium": "game", "editions": [
            {"id": "jp", "title_en": " ", "title_ja": "日本語版"},
            {"id": "both", "title_en": "Original", "title_ja": "日本語版"},
            {"id": "de", "title_de": "Deutsche Ausgabe"},
            {"id": "fallback", "title": [], "title_original": ""},
            "edition:legacy",
        ]}
        row = work_search_record(work, {})
        self.assertEqual(row["editions"], {"jp": "日本語版", "both": "Original",
                                          "de": "Deutsche Ausgabe", "fallback": "fallback",
                                          "legacy": "legacy"})
        self.assertNotIn("aliases", row)

    def test_builders_achievement_stays_with_edition_and_locale(self):
        for locale, translation in (("pt-BR", "Artista da fuga"), ("es-419", "Artista de la fuga")):
            args = options("dragon-quest", "dq-builders", locale)
            args.edition = "dq-builders-steam"
            args.find = "steam-2436570-achievement-trophy-01-tutorial"
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[3], translation)
            self.assertEqual(row[-1][0]["surface"], "published_game_achievement")
            args.edition = "dq-builders-2-steam"
            with self.assertRaisesRegex(ValueError, "Edition is not in this work"):
                ex.export(args)
            sequel = options("dragon-quest", "dq-builders-2", locale)
            sequel.edition = args.edition
            sequel.find = args.find
            self.assertFalse(ex.export(sequel))

    def test_torneko_interface_is_not_audio_or_subtitles(self):
        args = options("dragon-quest", "dq-torneko-classic-hd", "ja-JP")
        args.edition = "dq-torneko-classic-hd-steam"
        args.steam_app = "4027450"
        args.voice_details = True
        args.find = "voice"
        row, = ex.export(args)
        self.assertEqual(row[2:4], ["ja-JP", "absent"])
        self.assertEqual(row[4]["tracks"], ["interface"])
        args.steam_app = "410850"
        self.assertFalse(ex.export(args))

    def test_partial_track_list_does_not_assert_missing_dubs(self):
        args = options("dead-space", "dead-space-aftermath", "de-DE")
        args.edition = "dead-space-aftermath-apple-tv-de"
        args.listed_tracks = True
        args.localization_line = None
        row, = ex.export(args)
        self.assertEqual(row[:4], ["listing", args.edition, "de-DE", ["subtitles"]])
        args.locale = "en-US"
        self.assertEqual(ex.export(args)[0][3], ["subtitles", "sdh"])
        args.locale = "fr-FR"
        self.assertFalse(ex.export(args))

    def test_streaming_listing_does_not_cross_regions_or_media(self):
        args = options("dragon-quest", "dq-your-story", "tr")
        args.edition = "dq-your-story-netflix-de"
        args.localization_line = None
        args.listed_tracks = True
        self.assertEqual(ex.export(args)[0][3], ["subtitles"])
        args.edition = "dq-your-story-netflix-fr"
        self.assertFalse(ex.export(args))
        args.locale = "ja-JP"
        self.assertIn("audio_description", ex.export(args)[0][3])
        args.edition = "dq-your-story-netflix-jp"
        self.assertNotIn("audio_description", ex.export(args)[0][3])
        args.work = "dq-dai-tv-2020"
        with self.assertRaises(ValueError):
            ex.export(args)
        args.edition = "dq-dai-tv-2020-crunchyroll"
        args.all_locales = True
        self.assertEqual(len(ex.export(args)), 10)

    def test_public_track_list_is_positive_only_and_bound_to_the_listing(self):
        data = dict(id="sample", edition_type="distribution", platform="Netflix",
                    status="confirmed", evidence="source_backed", evidence_surface="public_track_list",
                    source={"url": "https://www.netflix.com/de/title/81170086"},
                    audio_languages=["ja-JP", "de-DE"], subtitle_languages=["de-DE", "tr"],
                    audio_description_locales=["ja-JP"])
        self.assertEqual(ex.listed_tracks(data, "tr"), [
            ["listing", "sample", "tr", ["subtitles"], data["source"]["url"]]])
        self.assertEqual(ex.listed_tracks(data, "fr-FR"), [])
        self.assertEqual([r[2:4] for r in ex.listed_tracks(data, None)],
                         [["de-DE", ["audio", "subtitles"]], ["ja-JP", ["audio", "audio_description"]],
                          ["tr", ["subtitles"]]])
        for change in (dict(status="candidate"), dict(evidence="inference"), dict(platform="Apple TV"),
                       dict(audio_languages="ja-JP"), dict(subtitle_languages=["en", "en"]),
                       dict(audio_description_locales=["en"]), dict(audio_languages=["invalid tag"]),
                       dict(source={"url": "https://www.netflix.com/de/title/81170086?extra=1"}),
                       dict(source={"url": "https://www.netflix.com.invalid/de/title/81170086"})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ex.listed_tracks({**data, **change}, "de-DE")

    def test_listing_query_rejects_non_media_and_export_selection(self):
        args = options("dead-space", "dead-space-2008")
        args.edition = "dead-space-2008-steam"
        args.listed_tracks = True
        args.localization_line = None
        with self.assertRaises(ValueError):
            ex.export(args)
        args = options("dead-space", "dead-space-downfall")
        args.edition = "dead-space-downfall-apple-tv-fr"
        args.listed_tracks = True
        args.localization_line = None
        args.voice = ["sample"]
        with self.assertRaises(ValueError):
            ex.export(args)

    def test_dragon_quest_same_translation_does_not_merge_products(self):
        for work, app, query in (
            ("dq-xi-s", "1295510", "steam-1295510-achievement-ach-trophy-00"),
            ("dq-i-ii-hd", "2893570", "steam-2893570-achievement-achievement-00"),
        ):
            args = options("dragon-quest", work, "de-DE")
            args.edition = work + "-steam"
            args.find = query
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[3], "Lebende Legende")
            self.assertIn("/achievements/" + app + "?", row[-1][0]["url"])
            args.find = "steam-2893570-" if work == "dq-xi-s" else "steam-1295510-"
            self.assertFalse(ex.export(args))

    def test_dragon_quest_catalogue_keeps_local_releases_and_previous_titles(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "dragon-quest" / "works"
        def game(slug):
            return json.loads((root / (slug + ".json")).read_bytes())["work"]

        ninth = game("dq-ix-ds")
        self.assertEqual({e["market"]: e["release_date"] for e in ninth["editions"]},
                         {"Japan": "2009-07-11", "Germany": "2010-07-23"})
        self.assertIn("Dragon Quest IX: Hüter des Himmels", work_search_record(ninth, {})["aliases"])
        online = work_search_record(game("dq-x-jp"), {})
        self.assertIn("オンライン", online["title"])
        self.assertNotEqual(online["title"], work_search_record(game("dq-x-offline"), {})["title"])
        twelfth = work_search_record(game("dq-xii"), {})
        self.assertEqual(twelfth["title"], "DRAGON QUEST XII: Beyond Dreams")
        self.assertIn("DRAGON QUEST XII: The Flames of Fate", twelfth["aliases"])
        self.assertIn("ドラゴンクエストXII　選ばれし運命の炎", twelfth["aliases"])

    def test_dead_space_extraction_preserves_the_medium(self):
        root = ex.ROOT / "bibles" / "dead-space" / "works"
        for suffix, medium in (("extraction", "game"), ("extraction-comic", "comic")):
            key = "dead-space-" + suffix
            work = json.loads((root / (key + ".json")).read_bytes())["work"]
            self.assertEqual((work["id"], work["medium"]), (key, medium))
            self.assertEqual(work["title_en"], "Dead Space Extraction")

    def test_film_listings_require_both_audio_and_subtitle_columns(self):
        for title, storefront, offer, expected in (
            ("downfall", "de", "umc.cmc.4nbqscfuuh8qghdhfmxkvepfg", [["subtitles"]]),
            ("downfall", "us", "umc.cmc.4nbqscfuuh8qghdhfmxkvepfg", []),
            ("aftermath", "de", "umc.cmc.41os3jwtb6rhiq9pscbhxe9gt", []),
        ):
            work = "dead-space-" + title
            args = options("dead-space", work, "de-DE")
            args.edition = work + "-apple-tv-" + storefront
            args.apple_tv_offer = storefront + ":" + offer
            args.localization_line = "film-l10n"
            args.find = "voice"
            args.voice_details = True
            self.assertEqual([r[-1]["tracks"] for r in ex.export(args)], expected)
            if title == "aftermath":
                args.locale = "en"
                self.assertFalse(ex.export(args))

    def test_dead_space_original_store_audio_and_remake_are_distinct(self):
        for edition, app, gog, expected in (
            ("dead-space-2008-gog", None, "dead_space", ["present"]),
            ("dead-space-2008-steam", "17470", None, ["absent"]),
            ("dead-space-2008-gog", "17470", None, []),
            ("dead-space-2008-steam", None, "dead_space", []),
            ("dead-space-2008-steam", "1693980", None, []),
        ):
            with self.subTest(edition=edition, app=app, gog=gog):
                args = options("dead-space", "dead-space-2008", "de-DE")
                args.edition, args.steam_app, args.gog_product = edition, app, gog
                args.find = "voice"
                self.assertEqual([r[3] for r in ex.export(args)], expected)

    def test_dead_space_remake_uses_its_own_achievements_and_legacy_voice_id(self):
        args = options("dead-space", "dead-space-2023", "de-DE")
        args.edition = "dead-space-2023-steam"
        args.steam_app = "1693980"
        args.find = "voice"
        row, = [r for r in ex.export(args) if r[0] == "voice"]
        self.assertEqual(row[3], "present")
        args.find = "voice-evidence-de-dead-space-2023-steam-1693980"
        self.assertEqual(ex.export(args)[0][1], args.find)
        args.find = "steam-1693980-achievement-"
        self.assertIn("Willkommen an Bord", [r[3] for r in ex.export(args)])
        args.find = "steam-1238060-achievement-"
        self.assertFalse(ex.export(args))

    def test_local_store_titles_are_searchable_without_claiming_released_audio(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "ace-attorney" / "works"
        for key, name in (("aa-trilogy", "逆転裁判123 成歩堂セレクション"),
                          ("aai-collection", "역전검사 1&2 미츠루기 셀렉션"),
                          ("apollo-trilogy", "逆轉裁判456 王泥喜精選集"),
                          ("aa-next-chapter", "逆転裁判：新章")):
            work = json.loads((root / (key + ".json")).read_bytes())["work"]
            result = work_search_record(work, {})
            self.assertEqual(result["title"], work["title_en"])
            self.assertEqual(result["aliases"].count(name), 1)
        announcement = json.loads((root / "aa-next-chapter.json").read_bytes())["work"]
        self.assertEqual(announcement["publication_status"], "announced_unreleased")
        for locale in ("en", "ja-JP", "de-DE"):
            args = options("ace-attorney", "aa-next-chapter", locale)
            args.steam_app = "5785190"
            args.find = "voice"
            self.assertFalse(ex.export(args))

    def test_achievement_source_marks_only_the_normalized_translation(self):
        args = options("ace-attorney", "aa-trilogy", "de-DE")
        args.edition = "edition:aa-trilogy:steam"
        args.term_sources = True
        args.find = "steam-787480-achievement-summary-achievements-08"
        row, = ex.export(args)
        self.assertEqual(row[3], "Wandel im Zirkuszelt")
        self.assertEqual(row[-1][0]["normalization"], "removed_terminal_space")
        args.find = "steam-787480-achievement-summary-achievements-30"
        reference_only, = ex.export(args)
        self.assertNotIn("normalization", reference_only[-1][0])

    def test_collection_languages_are_product_specific(self):
        for work, app, locale, state, tracks in (
            ("aa-trilogy", "787480", "pt-BR", "absent", ["interface", "subtitles"]),
            ("tgaa-chronicles", "1158850", "en", "absent", ["interface", "subtitles"]),
            ("apollo-trilogy", "2187220", "zh-CN", "present", ["interface", "audio", "subtitles"]),
            ("aai-collection", "2401970", "zh-TW", "absent", ["interface", "subtitles"]),
        ):
            with self.subTest(work=work, locale=locale):
                args = options("ace-attorney", work, locale)
                args.edition = "edition:" + work + ":steam"
                args.steam_app = app
                args.find = "voice"
                args.voice_details = True
                row, = ex.export(args)
                self.assertEqual(row[2:], [locale, state, {"tracks": tracks}])
                args.steam_app = "787480" if app != "787480" else "1158850"
                self.assertFalse(ex.export(args))

    def test_collection_achievement_does_not_replace_an_episode_title(self):
        for work, edition, query, expected in (
            ("aa-trilogy", "edition:aa-trilogy:steam", "steam-787480-achievement-summary-achievements-01",
             "loc-de-de-steam-787480-achievement-summary-achievements-01"),
            ("aa1", "aa1-remaster-de-patch", "first-turnabout", "loc-first-turnabout-game-l10n"),
        ):
            args = options("ace-attorney", work, "de-DE")
            args.edition = edition
            args.find = query
            row, = ex.export(args)
            self.assertEqual((row[1], row[3]), (expected, "Der erste Wandel"))
            args.find = "first-turnabout" if work == "aa-trilogy" else "steam-787480-achievement-"
            self.assertFalse(ex.export(args))

    def test_non_english_titles_can_supply_search_display_without_inventing_english(self):
        from repository import work_search_record

        for field in ("title_original", "title_ja", "title_ko", "title_zh", "title_de"):
            with self.subTest(field=field):
                work = {"medium": "book", "title_en": "  ", field: "Original"}
                self.assertEqual(work_search_record(work, {}), {"medium": "book", "title": "Original"})
                work["title"] = "Default"
                self.assertEqual(work_search_record(work, {})["title"], "Default")
                work["title_en"] = "English"
                self.assertEqual(work_search_record(work, {})["title"], "English")
        self.assertIsNone(work_search_record({"medium": "book", "aliases": ["Unverified"]}, {}))
        self.assertIsNone(work_search_record({"medium": "book", "title_ja": " "}, {}))
        self.assertIsNone(work_search_record({"title_ja": "Original"}, {}))

    def test_ace_attorney_manga_keep_their_source_language_and_status(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "ace-attorney" / "works"
        for slug in ("anime-manga", "anime-manga-express"):
            work = json.loads((root / (slug + ".json")).read_bytes())["work"]
            self.assertEqual(work["status"], "candidate")
            self.assertNotIn("title_en", work)
            record = work_search_record(work, {})
            self.assertEqual(record["title"], work["title_ja"])
            self.assertNotIn(work["title_ja"], record.get("aliases", []))

    def test_rogue_trader_expansions_require_their_own_product(self):
        for work, app in (("void-shadows", "2951990"), ("lex-imperialis", "3622820")):
            args = options("warhammer", work, "de-DE")
            args.edition = work + "-steam"
            args.steam_app = app
            args.voice_details = True
            args.find = "voice"
            row, = ex.export(args)
            self.assertEqual(row[2:], ["de-DE", "absent", {"tracks": ["interface", "subtitles"]}])
            args.locale = "en"
            english, = ex.export(args)
            self.assertEqual(english[3], "present")
            args.steam_app = "2186680"
            self.assertEqual(ex.export(args), [])
            args.steam_app = "3622820" if app == "2951990" else "2951990"
            self.assertEqual(ex.export(args), [])

    def test_warhammer_screen_works_keep_compilation_and_universes_separate(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "warhammer" / "works"

        def read(slug):
            return json.loads((root / (slug + ".json")).read_bytes())

        angels = work_search_record(read("angels-of-death")["work"], {})
        self.assertEqual(angels["medium"], "series")
        self.assertIn("angels-of-death-final-cut", angels["editions"])
        self.assertEqual(read("iron-within")["work"]["medium"], "film")
        self.assertEqual(read("hammer-and-bolter")["layer"]["parents"], ["franchise-warhammer"])
        self.assertEqual(read("blacktalon")["layer"]["parents"], ["universe-age-of-sigmar"])
        self.assertEqual(read("the-tithes")["layer"]["parents"], ["universe-warhammer-40000"])
        self.assertNotEqual(read("the-tithes")["work"]["id"], read("pariah-nexus")["work"]["id"])

    def test_sega_names_keep_their_medium_and_release_scope(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "yakuza-like-a-dragon" / "works"

        def read(slug):
            return json.loads((root / (slug + ".json")).read_bytes())["work"]

        for slug, medium in (("kurohyo", "game"), ("kurohyo-series", "series")):
            record = work_search_record(read(slug), {})
            self.assertEqual(record["medium"], medium)
            self.assertIn("クロヒョウ 龍が如く新章", record["aliases"])
            self.assertIn("흑표 용과 같이 신장", record["aliases"])
        first = read("yakuza")
        self.assertEqual(first["title_ja"], "龍が如く")
        self.assertIn("龍が如く 極", work_search_record(first, {})["aliases"])
        self.assertNotIn("龍が如く劇場版", work_search_record(first, {})["aliases"])
        self.assertEqual(read("like-a-dragon-film")["title_ja"], "龍が如く劇場版")
        gaiden = work_search_record(read("gaiden"), {})
        self.assertIn("人中之龙７外传 无名之龙", gaiden["aliases"])
        self.assertIn("人中之龍７外傳 英雄無名", gaiden["aliases"])

    def test_borderlands_shared_labels_and_reused_keys_keep_the_correct_source(self):
        same = []
        different = []
        for edition, app, label in (
            ("edition-borderlands-2-original-steam", "49520", "Ein Freund, ein guter Freund..."),
            ("edition-borderlands-2-vr-pc", "991260", "Zeitkiller"),
        ):
            args = options("tales-from-the-borderlands", "borderlands-2", "de-DE")
            args.edition = edition
            args.find = "-achievement-"
            args.term_sources = True
            hits = ex.export(args)
            rows = {r[-1][0]["reference"]: r for r in hits}
            self.assertEqual(len(hits), len(rows))
            for key, expected, group in (
                ("Achievement_17", "Herausforderung angenommen", same),
                ("Achievement_45", label, different),
            ):
                row = rows[key]
                group.append(row[1])
                self.assertEqual(row[3], expected)
                self.assertEqual(row[-1][0]["url"], "https://steamcommunity.com/achievements/" + app + "?l=german")
        self.assertEqual(same[0], same[1])
        self.assertNotEqual(different[0], different[1])

    def test_tales_steam_language_tables_use_store_rows(self):
        for work, edition, app in (
            ("new-tales-from-the-borderlands", "edition-new-tales-from-the-borderlands-standard-steam", "1454970"),
            ("tales-from-the-borderlands", "edition-tales-from-the-borderlands-rerelease-steam", "330830"),
        ):
            args = options("tales-from-the-borderlands", work, "ja-JP")
            args.edition = edition
            args.steam_app = app
            args.find = "voice"
            args.voice_details = True
            self.assertEqual(ex.export(args), [])
            args.locale = "fr-FR"
            row, = ex.export(args)
            self.assertEqual(row[3], "present" if app == "1454970" else "absent")
            args.steam_app = "330830" if app == "1454970" else "1454970"
            self.assertEqual(ex.export(args), [])

    def test_borderlands_2_vr_is_a_distinct_steam_product(self):
        args = options("tales-from-the-borderlands", "borderlands-2", "de-DE")
        args.edition = "edition-borderlands-2-vr-pc"
        args.steam_app = "49520"
        args.find = "voice"
        args.voice_details = True
        self.assertEqual(ex.export(args), [])
        args.steam_app = "991260"
        row, = ex.export(args)
        self.assertEqual(row[2:4], ["de-DE", "present"])

    def test_infinite_store_interface_does_not_imply_achievement_translation(self):
        args = options("halo", "halo-infinite", "da")
        args.edition = "halo-infinite-steam"
        args.steam_app = "1240440"
        args.find = "voice"
        args.voice_details = True
        track, = ex.export(args)
        self.assertIn("interface", track[-1]["tracks"])
        self.assertEqual(track[3], "absent")

        args = options("halo", "halo-infinite", "da")
        args.edition = "halo-infinite-steam"
        args.find = "halo-infinite-achievement-"
        self.assertEqual(ex.export(args), [])
        args.locale = "de-DE"
        args.term_sources = True
        rows = ex.export(args)
        references = {r[-1][0]["reference"] for r in rows}
        self.assertEqual(len(rows), 126)
        self.assertEqual(len(references), len(rows))
        for key in ("1_22", "1_24", "2_31", "3_7", "5_31"):
            self.assertIn("NEW_ACHIEVEMENT_" + key, references)
        args.edition = "halo-edition-infinite-multiplayer-beta-2021"
        self.assertEqual(ex.export(args), [])

    def test_spartan_titles_share_a_key_but_not_its_translation_or_dub(self):
        for work, edition, app, name, state in (
            ("halo-spartan-assault", "halo-edition-spartan-assault-steam-2014",
             "277430", "Überrannt", "present"),
            ("halo-spartan-strike", "edition:halo-spartan-strike:steam",
             "324570", "Willkommen in Neu-Mombasa", "absent"),
        ):
            args = options("halo", work, "de-DE")
            args.edition = edition
            args.term_sources = True
            args.find = "steam-" + app + "-achievement-"
            row, = [r for r in ex.export(args) if r[-1][0]["reference"] == "Achievement 1"]
            self.assertEqual(row[3], name)
            self.assertEqual(row[-1][0]["url"], "https://steamcommunity.com/achievements/" + app + "?l=german")
            args.term_sources = False
            args.find = "voice"
            args.voice_details = True
            args.steam_app = app
            track, = ex.export(args)
            self.assertEqual(track[2:4], ["de-DE", state])
            args.steam_app = "324570" if app == "277430" else "277430"
            self.assertEqual(ex.export(args), [])

    def test_pixel_remasters_have_distinct_master_achievements(self):
        for number, (roman, total) in enumerate(zip(
            ("i", "ii", "iii", "iv", "v", "vi"), (17, 18, 21, 21, 27, 26)
        ), start=1):
            work = "ff-" + roman
            args = options("final-fantasy", work, "de-DE")
            args.edition = "edition:" + work + ":pixel-remaster-steam"
            args.find = "ff-pixel-achievement-"
            args.term_sources = True
            rows = ex.export(args)
            self.assertEqual(len(rows), total)
            self.assertEqual(len({r[-1][0]["reference"] for r in rows}), total)
            master, = [r for r in rows if r[-1][0]["reference"] == "all_achievement"]
            self.assertEqual(master[3], f"FF{number}-Legende")
            self.assertTrue(master[1].endswith("-master-of-" + roman))

    def test_ffix_steam_names_cover_the_extended_public_list(self):
        args = options("final-fantasy", "ff-ix", "de-DE")
        args.edition = "edition:ff-ix:steam"
        args.term_sources = True
        args.find = "Coming Together II"
        row, = ex.export(args)
        self.assertEqual(row[3], "Meisterschmied")
        self.assertEqual(row[-1], [{
            "surface": "published_game_achievement",
            "reference": "CgkIgrPmjcATEAIQCQ",
            "url": "https://steamcommunity.com/achievements/377840?l=german",
        }])

    def test_mkx_achievement_beyond_initial_web_headings(self):
        args = options("mortal-kombat", "mk-x", "de-DE")
        args.edition = "edition:mk-x:steam"
        args.term_sources = True
        args.find = "steam-307780-achievement-"
        rows = ex.export(args)
        self.assertEqual(len(rows), 71)
        self.assertEqual(len({row[1] for row in rows}), 71)
        row, = [r for r in rows if r[-1][0]["reference"] == "All I Do Is Win"]
        self.assertEqual(row[3], "Sieg um Sieg")
        self.assertEqual(row[-1][0]["surface"], "published_game_achievement")
        args.edition = "mk-x-xl"
        self.assertEqual(ex.export(args), [])

    def test_mk11_spanish_variants_and_missing_store_language(self):
        for locale, translation, voice in (
            ("es-ES", "Preparado para kompetir", "absent"),
            ("es-419", "Listo para kompetir", "present"),
        ):
            args = options("mortal-kombat", "mk-11", locale)
            args.edition = "edition:mk-11:steam"
            args.find = "Ready To Kompete"
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[3], translation)
            self.assertEqual(row[-1][0]["reference"], "trophy-ID002")
            args.edition = "mk-11-aftermath"
            self.assertEqual(ex.export(args), [])

            args = options("mortal-kombat", "mk-11", locale)
            args.edition = "edition:mk-11:steam"
            args.voice_details = True
            args.steam_app = "976310"
            args.find = "voice"
            track, = ex.export(args)
            self.assertEqual(track[2:4], [locale, voice])

        # An unlisted language is not a negative voice claim.
        args = options("mortal-kombat", "mk-11", "ko-KR")
        args.edition = "edition:mk-11:steam"
        args.steam_app = "976310"
        args.voice_details = True
        args.find = "voice"
        self.assertEqual(ex.export(args), [])

    def test_reload_character_labels_keep_their_publisher_scope(self):
        args = options("persona", "p3", "ko-KR")
        args.find = "Yukari Takeba"
        args.term_sources = True
        for edition in ("p3-reload", "edition:p3:reload-steam"):
            args.edition = edition
            row, = ex.export(args)
            self.assertEqual(row[2:4], ["character:yukari", "타케바 유카리"])
            self.assertEqual(row[-1], [{
                "url": "https://asia.sega.com/p3r/kr/",
                "surface": "publisher_web_copy",
                "reference": "chara2",
            }])
        for edition in ("p3-portable-new", "edition:p3:portable-steam"):
            args.edition = edition
            self.assertEqual(ex.export(args), [])

    def test_portable_and_reload_keep_terms_and_achievements_separate(self):
        for old, steam, app, key, title in (
                ("p3-portable-new", "edition:p3:portable-steam", "1809700", "ACHIEVEMENT_010", "Fusionsprofi"),
                ("p3-reload", "edition:p3:reload-steam", "2161700", "ACH_GET_EXAM_TOP", "Klassenbester")):
            with self.subTest(edition=steam):
                args = options("persona", "p3")
                args.term_sources = True
                args.find = "Schatten"
                for edition in (old, steam):
                    args.edition = edition
                    rows = ex.export(args)
                    self.assertTrue(any(r[-2] == "Schatten" for r in rows))
                args.find = key
                row, = ex.export(args)
                self.assertEqual(row[-2], title)
                self.assertEqual(row[-1][0]["url"], "https://steamcommunity.com/achievements/" + app + "?l=german")
                for term in ("Yasogami High", "Shujin-Akademie"):
                    args.find = term
                    self.assertEqual(ex.export(args), [])

    def test_expansion_purchase_listing_does_not_replace_playable_release(self):
        path = ex.ROOT / "bibles" / "final-fantasy" / "works" / "ff-xi-vision-of-abyssea.json"
        work = json.loads(path.read_bytes())["work"]
        self.assertEqual(work["release_date"], "2010-06-22")
        self.assertEqual(work["title_ja"], "ファイナルファンタジーXI 追加シナリオ 禁断の地アビセア")
        urls = {source["url"] for source in work["additional_sources"]}
        self.assertIn("https://www.playonline.com/ff11/topics/backnumber/201006/topics_all.html", urls)

    def test_japanese_titles_distinguish_port_and_animation_from_original(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "final-fantasy" / "works"
        for slug, medium, name in (("ff-crystal-defenders", "game", "クリスタル ガーディアンズ"),
                                   ("ff-legend-of-the-crystals", "series", "ファイナルファンタジー（OVA）")):
            with self.subTest(slug=slug):
                work = json.loads((root / (slug + ".json")).read_bytes())["work"]
                record = work_search_record(work, {})
                self.assertEqual(record["medium"], medium)
                self.assertIn(name, record["aliases"])
                self.assertNotEqual(work.get("title_ja"), name)
        first = json.loads((root / "ff-i.json").read_bytes())["work"]
        self.assertNotIn("ファイナルファンタジー（OVA）", work_search_record(first, {})["aliases"])

    def test_japanese_main_titles_are_indexed_alongside_qualified_regional_names(self):
        from repository import work_search_record

        root = ex.ROOT / "bibles" / "final-fantasy" / "works"
        numbers = "i ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi".split()
        for number in numbers:
            with self.subTest(number=number):
                path = root / ("ff-" + number + ".json")
                work = json.loads(path.read_bytes())["work"]
                record = work_search_record(work, {})
                suffix = number.upper() if number != "i" else ""
                self.assertIn("ファイナルファンタジー" + suffix, record["aliases"])
                self.assertEqual(record["title"], ("Final Fantasy " + suffix).strip())
                if number in {"iv", "vi"}:
                    regional = "Final Fantasy " + ("II" if number == "iv" else "III")
                    self.assertIn(regional + " (North America)", record["aliases"])
                    self.assertNotIn(regional, record["aliases"])

    def test_ffxi_bulletin_keeps_historical_terms_out_of_game_editions(self):
        args = options("final-fantasy", "ff-xi", "de")
        args.find = "Tactical Guard"
        args.term_sources = True
        self.assertEqual(ex.export(args), [])
        for edition in ("edition:ff-xi:windows", "edition:ff-xi:ultimate-seekers"):
            args.edition = edition
            self.assertEqual(ex.export(args), [])
        args.edition = "ff-xi-update-2010-06-22"
        row, = ex.export(args)
        self.assertEqual(row[-2], "Taktisches Beschützen")
        source, = row[-1]
        self.assertEqual(source["surface"], "publisher_update_notes")
        self.assertEqual(source["version"], "2010-06-22")
        self.assertEqual(source["reference"], "trait MNK-77,PUP-80")
        args.find = "voice"
        args.term_sources = False
        self.assertEqual(ex.export(args), [])

    def test_ff_3d_remake_and_tactics_collection_do_not_leak_into_other_editions(self):
        for work, edition, key, label, excluded in (
                ("ff-iv", "3d-pc", "com.square_enix.ff4_achievement001", "Treuer Kunde",
                 ("3d-ds", "pixel-remaster-steam")),
                ("ff-tactics", "ivalice-chronicles-steam", "1006", "Verlässliche Gefährten",
                 ("ivalice-chronicles-classic", "ivalice-chronicles-enhanced"))):
            with self.subTest(work=work):
                args = options("final-fantasy", work)
                args.edition = "edition:" + work + ":" + edition
                args.term_sources = True
                args.find = key
                row, = ex.export(args)
                self.assertEqual(row[-2], label)
                source, = row[-1]
                self.assertEqual(source["reference"], key)
                for other in excluded:
                    args.edition = "edition:" + work + ":" + other
                    self.assertEqual(ex.export(args), [])

    def test_japanese_audio_does_not_imply_japanese_interface_or_subtitles(self):
        for locale, state, tracks in (("ja-JP", "present", ["audio"]),
                                      ("de-DE", "absent", ["interface", "subtitles"])):
            with self.subTest(locale=locale):
                args = options("final-fantasy", "ff-xiii", locale)
                args.find = "voice"
                args.voice_details = True
                args.steam_app = "292120"
                args.edition = "edition:ff-xiii:pc"
                item, = ex.export(args)
                self.assertEqual(item[2:], [locale, state, {"tracks": tracks}])

    def test_eighth_game_achievement_is_bound_to_its_steam_release(self):
        for edition, app, key, label in (
                ("steam-39150", "39150", "TOTAL_KILLS_100", "100 erlegt"),
                ("remastered-steam", "1026680", "NEW_ACHIEVEMENT_1_10", "100 Siege")):
            with self.subTest(edition=edition):
                args = options("final-fantasy", "ff-viii")
                args.edition = "edition:ff-viii:" + edition
                args.find = key
                args.term_sources = True
                matches = ex.export(args)
                expected = {key: label}
                if app == "39150":
                    expected["TOTAL_KILLS_1000"] = "1.000 erlegt"
                self.assertEqual(len(matches), len(expected))
                self.assertEqual({r[-1][0]["reference"]: r[-2] for r in matches}, expected)
                row, = [r for r in matches if r[-1][0]["reference"] == key]
                self.assertEqual(row[-2], label)
                source, = row[-1]
                self.assertEqual(source["reference"], key)
                self.assertEqual(source["url"], "https://steamcommunity.com/achievements/" + app + "?l=german")
                args.edition = "edition:ff-viii:pc-jp"
                self.assertEqual(ex.export(args), [])

    def test_thirteenth_game_and_sequel_reuse_an_achievement_key(self):
        for work, edition, label in (("ff-xiii", "pc", "Kampfgeist"),
                                     ("ff-xiii-2", "steam", "Geöffnete Augen")):
            with self.subTest(work=work):
                args = options("final-fantasy", work)
                args.edition = "edition:" + work + ":" + edition
                args.find = "ACV_EVENT_00"
                row, = ex.export(args)
                self.assertEqual(row[-1], label)

    def test_pixel_remaster_shared_achievement_keys_do_not_override_other_games(self):
        for work, app, label in (("ff-i", "1173770", "Gefeierter Krieger"),
                                 ("ff-iv", "1173800", "Erfahrener Krieger")):
            args = options("final-fantasy", work)
            args.edition = "edition:" + work + ":pixel-remaster-steam"
            args.find = "monster_hunt_500"
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[-2], label)
            source, = row[-1]
            self.assertEqual(source["url"], "https://steamcommunity.com/achievements/" + app + "?l=german")
            args.edition = "edition:" + work + ":pixel-remaster"
            self.assertEqual(ex.export(args), [])

    def test_pixel_remaster_same_english_label_can_have_two_spanish_forms(self):
        for work, label in (("ff-i", "Salón de la fama de los paladines"),
                            ("ff-iii", "Los más fuertes de la historia")):
            args = options("final-fantasy", work, "es-ES")
            args.edition = "edition:" + work + ":pixel-remaster-steam"
            args.find = "level_all_50"
            row, = ex.export(args)
            self.assertEqual(row[-1], label)

    def test_pixel_remaster_table_is_bound_to_the_windows_listing(self):
        args = options("final-fantasy", "ff-ii", "th")
        args.edition = "edition:ff-ii:pixel-remaster-steam"
        args.steam_app = "1173780"
        args.find = "voice"
        args.voice_details = True
        item, = ex.export(args)
        self.assertEqual(item[2:], ["th", "absent", {"tracks": ["interface"]}])
        args.steam_app = "1173770"
        self.assertEqual(ex.export(args), [])
        args.steam_app = "1173780"
        args.edition = "edition:ff-ii:pixel-remaster-console"
        self.assertEqual(ex.export(args), [])

    def test_imperial_guard_uses_only_the_selected_store_or_manual(self):
        args = options("warhammer", "dawn-of-war", "de-DE")
        args.find = "loc-game-fortyk-imperial-guard"
        args.term_sources = True
        args.edition = "edition-dawn-of-war-definitive"
        row, = ex.export(args)
        self.assertEqual(row[-2], "Imperiale Armee")
        source, = row[-1]
        self.assertIn("/app/3556750/", source["url"])
        self.assertEqual(source["reference"], "game_area_description:li:5")
        args.edition = "edition-dawn-of-war-anniversary-classic"
        self.assertEqual(ex.export(args), [])
        args.work = "darktide"
        args.edition = "darktide-steam"
        previous, = ex.export(args)
        self.assertIn("/app/1361210/", previous[-1][0]["url"])

    def test_darktide_city_names_keep_chinese_variants_separate(self):
        args = options("warhammer", "darktide")
        args.edition = "darktide-steam"
        args.find = "fortyk-tertium"
        args.all_locales = True
        names = {row[0]: row[-1] for row in ex.export(args)}
        self.assertEqual(names["zh-CN"], "特提恩")
        self.assertEqual(names["zh-TW"], "特提姆")

    def test_voice_features_reject_inconsistent_tracks_and_unstructured_notes(self):
        row = {"id": "test", "platform": "Apple TV", "audio_description_locales": ["en"]}
        with self.assertRaisesRegex(ValueError, "without audio"):
            ex.track_details(row, "en", ["subtitles"])
        row["audio_description_locales"] = "en"
        with self.assertRaisesRegex(ValueError, "list of locales"):
            ex.track_details(row, "en", ["audio"])
        row = {"id": "test", "platform": "Apple TV", "notes": "private", "sdh_locales": ["fr"]}
        self.assertEqual(ex.track_details(row, "de", ["audio"]), {"tracks": ["audio"], "accessibility": []})
        with self.assertRaisesRegex(ValueError, "without subtitles"):
            ex.track_details(row, "fr", ["audio"])

    def test_voice_details_are_optional_and_storefront_specific(self):
        args = options("minecraft", "a-minecraft-movie", "de-DE")
        args.localization_line = "film-l10n"
        args.find = "voice"
        for country, tracks, features in (
            ("us", ["subtitles"], ["sdh"]),
            ("de", ["audio", "subtitles"], ["audio_description", "sdh"]),
        ):
            args.edition = "a-minecraft-movie-apple-tv-" + country
            args.apple_tv_offer = country + ":umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"
            args.voice_details = False
            basic, = ex.export(args)
            self.assertEqual(len(basic), 4)
            args.voice_details = True
            detailed, = ex.export(args)
            self.assertEqual(detailed[:4], basic)
            self.assertEqual(detailed[4], {"tracks": tracks, "accessibility": features})
            args.apple_tv_offer = "fr:umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"
            self.assertEqual(ex.export(args), [])

    def test_voice_details_compare_all_languages_without_selecting_terms(self):
        args = options("marvel-cinematic-and-games", "sm-2018", "ar")
        args.edition = "edition-sm-2018-pc-remastered"
        args.steam_app = "1817070"
        args.voice_details = args.all_locales = True
        args.find = "voice"
        rows = ex.export(args)
        self.assertEqual(len(rows), 22)
        self.assertTrue(all(r[:2] == ["voice", "audio-sm-2018-steam"] for r in rows))
        self.assertEqual([r[2] for r in rows], sorted({r[2] for r in rows}))
        arabic, = [r for r in rows if r[2] == "ar"]
        self.assertEqual(arabic[-1], {"tracks": ["audio"]})
        self.assertEqual(args.locale, "ar")
        args.steam_app = "1817190"
        self.assertEqual(ex.export(args), [])

    def test_voice_details_reject_ambiguous_requests(self):
        args = options("warhammer", "space-marine-2")
        args.edition = "space-marine-2-steam"
        args.voice_details = True
        args.find = "voice"
        with self.assertRaises(ValueError):
            ex.export(args)
        args.steam_app = "2183900"
        args.term_sources = True
        with self.assertRaises(ValueError):
            ex.export(args)
        args.term_sources = False
        for args.find in (None, "   "):
            with self.assertRaises(ValueError):
                ex.export(args)

    def test_japanese_copper_golem_spelling_and_key_follow_game_edition(self):
        args = options("minecraft", "minecraft", "ja-JP")
        args.find = "mc-entity-copper-golem"
        args.term_sources = True
        for edition, target, key in (
            ("minecraft-bedrock", "銅ゴーレム", "entity.copper_golem.name"),
            ("minecraft-java", "カッパーゴーレム", "entity.minecraft.copper_golem"),
        ):
            args.edition = edition
            row, = ex.export(args)
            self.assertEqual(row[-2], target)
            source, = row[-1]
            self.assertEqual(source["reference"], key)

    def test_minecraft_resource_normalization_is_visible_in_selected_locale(self):
        args = options("minecraft", "minecraft", "kn-IN")
        args.edition = "minecraft-java"
        args.find = "item.minecraft.shears"
        args.term_sources = True
        row, = ex.export(args)
        self.assertEqual(row[-2], "ಕತ್ತರಿ")
        self.assertEqual(row[-1][0]["normalization"], "removed_initial_lf")
        args.edition = "minecraft-bedrock"
        self.assertEqual(ex.export(args), [])

    def test_arabic_audio_and_text_are_independent_across_marvel_games(self):
        for work, edition, app, tracks in (
            ("sm-2018", "edition-sm-2018-pc-remastered", "1817070", ["audio"]),
            ("sm-miles-morales", "edition-sm-miles-morales-pc", "1817190", ["audio"]),
            ("sm-2", "edition-sm-2-pc-standard", "2651280", ["interface", "audio", "subtitles"]),
            ("gotg-2021", "gotg-2021-steam", "1088850", ["interface", "subtitles"]),
        ):
            args = options("marvel-cinematic-and-games", work, "ar")
            args.edition = edition
            args.steam_app = app
            args.voice = ["audio-" + work + "-steam"]
            item, = ex.export(args)["layers"][0]["entries"]
            self.assertEqual(item["value"]["tracks"], tracks)
            args.steam_app = "2651280" if app != "2651280" else "1817070"
            with self.assertRaises(ValueError):
                ex.export(args)

    def test_achievement_reference_preserves_punctuation_across_id_conversion(self):
        args = options("marvel-cinematic-and-games", "sm-2018", "de-DE")
        args.edition = "edition-sm-2018-pc-remastered"
        args.find = "r&d"
        args.term_sources = True
        item, = ex.export(args)
        self.assertEqual(item[2:4], ["term:sm-2018-achievement-r-d", "Forschung & Entwicklung"])
        self.assertEqual(item[-1][0]["reference"], "r&d")
        args.edition = "edition-sm-2018-ps5-remastered"
        self.assertEqual(ex.export(args), [])

    def test_total_war_manual_garrison_preserves_three_distinct_sources(self):
        for suffix, slug, label in (("", "warhammertw", "Garnison zeigen"),
                                    ("-2", "warhammer2tw", "Garnison anzeigen"),
                                    ("-3", "warhammer3tw", "Garnison zeigen")):
            work = "total-war-warhammer" + suffix
            args = options("warhammer", work, "de-DE")
            args.edition = work + "-linux"
            args.find = "fantasy-tww-show-garrison"
            args.term_sources = True
            row, = ex.export(args)
            self.assertEqual(row[-2], label)
            source, = row[-1]
            self.assertIn("/de/manuals/" + slug + "/latest/linux/", source["url"])
            args.edition = work + "-steam"
            self.assertEqual(ex.export(args), [])

    def test_rites_label_is_not_confirmed_for_dilemmas(self):
        args = options("warhammer", "total-war-warhammer-2", "pt-BR")
        args.edition = args.work + "-linux"
        args.find = "Mostrar Ritos"
        row, = ex.export(args)
        self.assertEqual(row[2], "term:fantasy-tww-show-book-of-rites")
        args.find = "fantasy-tww-show-dilemmas"
        self.assertEqual(ex.export(args), [])

    def test_brazilian_manual_conflict_does_not_inherit_survival_instinct(self):
        for work, expected in (("tr-2013", ["Instinto de sobrevivência"]),
                               ("tr-rise", ["Instintos de Sobrevivência"]), ("tr-shadow", [])):
            args = options("tomb-raider", work, "pt-BR")
            args.edition = "edition-" + work + "-feral-mac-steam"
            args.find = "gamepad-survival-instinct"
            self.assertEqual([r[-1] for r in ex.export(args)], expected)

    def test_brazilian_dawn_of_war_manual_has_its_own_reference(self):
        args = options("warhammer", "dawn-of-war-3", "pt-BR")
        args.edition = "edition-dawn-of-war-3-feral-mac-steam"
        args.find = "dow3-control-quick-save"
        args.term_sources = True
        item, = ex.export(args)
        self.assertEqual(item[-2], "Salvamento rápido")
        source, = item[-1]
        self.assertIn("/BR/manuals/dawnofwar3/", source["url"])
        self.assertEqual(source["reference"], "i_controls_d_advanced_cont:tr:6")

    def test_japanese_skyrim_title_discloses_removed_english_suffix(self):
        args = options("the-elder-scrolls", "tes5-skyrim", "ja-JP")
        args.find = "NEW_ACHIEVEMENT_2_0"
        args.edition = "tes5-skyrim-special-steam"
        args.term_sources = True
        item, = ex.export(args)
        self.assertEqual(item[-2], "ブリーク・フォール墓地")
        source, = item[-1]
        self.assertEqual(source["normalization"], "removed_matching_english_suffix")

    def test_source_export_excludes_arbitrary_normalization_notes(self):
        row = {"id": "test", "source": {"url": "https://example.org/", "normalization": "private note"}}
        self.assertNotIn("normalization", ex.term_sources(row, [])[0])

    def test_find_hides_the_other_platforms_manual_reference(self):
        args = options("middle-earth", "shadow-of-mordor", "de-DE")
        args.term_sources = True
        mac = "i_controls_gamepad:tr:3:5.png"
        linux = "i_controls_gamepad_linux:tr:3:5.png"
        for suffix, current, other in (("mac-steam", mac, linux), ("linux", linux, mac)):
            with self.subTest(platform=suffix):
                args.edition = "shadow-of-mordor-goty-feral-" + suffix
                args.find = current
                row, = ex.export(args)
                self.assertEqual(row[3], "Die Geisterwelt betreten")
                self.assertEqual(row[-1][0]["reference"], current)
                args.find = other
                self.assertFalse(list(ex.export(args)))

    def test_identical_level_key_is_local_to_selected_lego_game(self):
        for work, name, product in (("lego-lotr", "Der schwarze Reiter", "214510"),
                                    ("lego-hobbit", "Ein unerwartetes Fest", "285160")):
            with self.subTest(work=work):
                args = options("middle-earth", work, "de-DE")
                args.edition, args.find = work + "-steam", "COMPLETE_STORYEVENT2"
                args.term_sources = True
                row, = ex.export(args)
                self.assertEqual(row[3], name)
                self.assertEqual(row[-1][0]["url"], f"https://steamcommunity.com/achievements/{product}?l=german")

    def test_trader_wording_and_resource_key_follow_minecraft_edition(self):
        for edition, wording, key in (
            ("minecraft-java", "Vendedor ambulante", "entity.minecraft.wandering_trader"),
            ("minecraft-bedrock", "Vendedor errante", "entity.wandering_trader.name"),
        ):
            with self.subTest(edition=edition):
                args = options("minecraft", "minecraft", "es-ES")
                args.edition, args.find, args.term_sources = edition, "Wandering Trader", True
                row, = ex.export(args)
                self.assertEqual(row[3], wording)
                self.assertEqual(row[-1][0]["reference"], key)
                args.find = key
                self.assertEqual(list(ex.export(args)), [row])

    def test_jedi_search_prefers_track_details_but_keeps_direct_access(self):
        for work, app, old in (("jedi-fallen-order", "1172380", "74701"),
                               ("jedi-survivor", "1774580", "201156")):
            with self.subTest(work=work):
                args = options("star-wars", work, "de-DE")
                args.edition, args.steam_app = work + "-steam", app
                args.find = "voice"
                self.assertEqual([r for r in ex.export(args) if r[0] == "voice"],
                                 [["voice", f"audio-{work}-steam", "de-DE", "present"]])
                args.find = f"voice-evidence-de-{work}-igdb-{old}"
                self.assertIn(["voice", args.find, "de-DE", "present"], ex.export(args))
                args.find, args.steam_app = "voice", "99999999"
                self.assertFalse([r for r in ex.export(args) if r[0] == "voice"])

    def test_lightsaber_translation_keeps_older_game_wording(self):
        for work, expected in (("kotor", "Laserschwert"), ("jedi-fallen-order", "Lichtschwert"),
                               ("jedi-survivor", "Lichtschwert")):
            with self.subTest(work=work):
                args = options("star-wars", work, "de-DE")
                if work != "kotor":
                    args.edition = work + "-steam"
                args.find = "concept:lightsaber"
                term, = ex.export(args)
                self.assertEqual(term[3], expected)

    def test_resident_evil_difficulty_has_work_specific_wording(self):
        for work, target, app in (("re2-2019", "专家", "883710"),
                                  ("re3-2020", "专家", "952060"),
                                  ("re4-2023", "硬核", "2050650"),
                                  ("re-village", "硬核", "1196590")):
            with self.subTest(work=work):
                args = options("resident-evil", work, "zh-CN")
                args.edition = work + "-steam"
                args.find = "term:difficulty-hardcore"
                args.term_sources = True
                row, = ex.export(args)
                self.assertEqual(row[3], target)
                self.assertEqual(row[-1][0]["url"], f"https://steamcommunity.com/achievements/{app}?l=schinese")
        args = options("resident-evil", "re4-2005", "zh-CN")
        args.find = "term:difficulty-hardcore"
        self.assertFalse(list(ex.export(args)))
        args = options("resident-evil", "re4-2023", "de-DE")
        args.edition = "re4-2023-steam"
        args.steam_app = "2231770"
        args.find = "audio-re4-2023-steam"
        self.assertFalse(list(ex.export(args)))

    def test_find_roundtrips_manual_reference_in_the_selected_edition(self):
        args = options("warhammer", "chaos-rising", "de-DE")
        args.edition = "edition-chaos-rising-feral-mac-steam"
        args.term_sources = True
        args.find = "Chaoslord"
        row, = ex.export(args)
        args.find = row[-1][0]["reference"]
        self.assertEqual(args.find, "i_7a_heroes:strong:1")
        self.assertEqual(list(ex.export(args)), [row])
        args.all_locales = True
        self.assertIn(["de-DE", *row], list(ex.export(args)))
        args.edition = "original-release"
        self.assertFalse(list(ex.export(args)))

    def test_shared_gamepad_label_selects_matching_manual(self):
        ids = set()
        for work, slug in (("tr-2013", "tombraider"), ("tr-rise", "riseofthetombraider"),
                           ("tr-shadow", "shadowofthetombraider")):
            args = options("tomb-raider", work, "de")
            args.edition = f"edition-{work}-feral-mac-steam"
            args.find = "gamepad-reload"
            args.term_sources = True
            row, = ex.export(args)
            ids.add(row[1])
            self.assertEqual(row[3], "Nachladen")
            citation, = row[-1]
            self.assertEqual(citation["url"], f"https://www.feralinteractive.com/de/manuals/{slug}/latest/steam/")
            self.assertEqual(citation["surface"], "game_manual")
            args.edition = "original-release"
            self.assertFalse(list(ex.export(args)))
        self.assertEqual(len(ids), 1)

    def test_warhammer_unlisted_language_is_distinct_from_subtitles_only(self):
        cases = (("dakka-squadron-flyboyz", "1253190", None),
                 ("necromunda-underhive-wars", "566440", "absent"),
                 ("necromunda-hired-gun", "1222370", "present"))
        for work, product, state in cases:
            with self.subTest(work=work):
                args = options("warhammer", work, "de-DE")
                args.steam_app = product
                args.edition = work + "-steam"
                args.find = "voice"
                self.assertEqual([row[3] for row in ex.export(args) if row[0] == "voice"],
                                 [] if state is None else [state])

    def test_same_ability_label_keeps_hero_specific_evidence(self):
        args = options("overwatch", "overwatch-steam", "de-DE")
        args.edition = "overwatch-steam-steam"
        args.find = "Mech anfordern"
        args.term_sources = True
        rows = {r[2]: r for r in ex.export(args)}
        for hero in ("dva", "dmon"):
            row = rows[f"term:ow-{hero}-call-mech"]
            self.assertEqual(row[3], "Mech anfordern")
            citation, = row[-1]
            self.assertEqual(citation["reference"], f"{hero}-abilities/call-mech")
            self.assertEqual(citation["url"], f"https://overwatch.blizzard.com/de-de/heroes/{hero}/")

    def test_mario_film_store_region_does_not_infer_language_region(self):
        for locale, state in (("de", "present"), ("is", "absent"), ("de-DE", None)):
            with self.subTest(locale=locale):
                args = options("super-mario", "super-mario-bros-movie-2023", locale)
                args.localization_line = "film-l10n"
                args.edition = args.work + "-apple-tv-de"
                args.apple_tv_offer = "de:umc.cmc.lnitkepcr7q85n755kia38uc"
                args.find = "voice"
                found = list(ex.export(args))
                if state is None:
                    self.assertFalse(found)
                else:
                    self.assertEqual(found, [["voice", "audio-" + args.edition, locale, state]])
                args.apple_tv_offer = "us:umc.cmc.lnitkepcr7q85n755kia38uc"
                self.assertFalse(list(ex.export(args)))

    def test_infected_terms_stay_with_the_game_and_region(self):
        args = options("the-last-of-us", "tlou-game", "es-MX")
        args.find = "bloater"
        args.term_sources = True
        row, = ex.export(args)
        self.assertEqual(row[3], "Gordinflón")
        self.assertEqual(row[-1][0]["url"], "https://www.playstation.com/es-mx/the-last-of-us/")
        args = options("the-last-of-us", "tlou-hbo-season-2", "es-MX")
        args.find = "loc-es-mx-game-l10n"
        self.assertEqual(list(ex.export(args)), [])

    def test_martyr_store_term_and_audio_are_separate(self):
        args = options("warhammer", "inquisitor-martyr", "de-DE")
        args.edition = "inquisitor-martyr-steam"
        args.term = ["loc-de-de-inquisitor-martyr-caligari-sector"]
        row, = packet(ex.export(args), "de-DE")["entries"]
        self.assertEqual(row["check"]["value"], "Caligari-Sektor")
        args.term = []
        args.find = "voice"
        args.steam_app = "527430"
        voice, = ex.export(args)
        args.find = None
        args.voice = [voice[1]]
        row, = packet(ex.export(args), "de-DE")["entries"]
        self.assertEqual(row["value"]["tracks"], ["interface", "subtitles"])
        self.assertEqual(row["value"]["state"], "absent")

    def test_champion_ability_and_passive_paths_are_distinct(self):
        args = options("arcane-league-of-legends", "league-of-legends")
        args.edition, args.term_sources = "lol-windows", True
        for args.find, expected in (("data.Jinx.spells[0].name", "Waffenwechsel!"),
                                    ("data.Jinx.passive.name", "Ich werd' verrückt!")):
            item, = ex.export(args)
            self.assertEqual(item[3], expected)
            self.assertEqual(item[-1][0]["reference"], args.find)
            self.assertTrue(item[-1][0]["url"].endswith("/de_DE/champion/Jinx.json"))
        args.edition, args.work = "original-release", "arcane-season-1"
        self.assertEqual(ex.export(args), [])

    def test_riot_item_key_selects_only_the_game(self):
        args = options("arcane-league-of-legends", "league-of-legends")
        args.find, args.term_sources = "data.1038.name", True
        for args.edition in ("lol-windows", "lol-macos"):
            item, = ex.export(args)
            self.assertEqual(item[3], "Riesenschwert")
            self.assertEqual(item[4][0]["reference"], args.find)
            self.assertTrue(item[4][0]["url"].endswith("/de_DE/item.json"))
        args.work, args.edition = "arcane-season-1", "original-release"
        self.assertEqual(ex.export(args), [])

    def test_map_key_keeps_display_text_and_installed_build(self):
        args = options("stardew-valley", "stardew-valley")
        args.edition, args.find = "stardew-valley-steam", "GingerIsland_South_Dock"
        args.term_sources = True
        item, = ex.export(args)
        self.assertEqual(item[3], "Willys Boot")
        source, = item[-1]
        self.assertEqual(source["surface"], "installed_game_string")
        self.assertEqual(source["reference"], "Strings/WorldMap:GingerIsland_South_Dock")
        self.assertEqual(source["build"], "16826371")
        args.edition = "original-release"
        self.assertEqual(ex.export(args), [])

    def test_combat_guide_excludes_disputed_weapon_only(self):
        args = options("god-of-war", "gow-ragnarok-2022", "hu-HU")
        args.edition, args.find = "ps4-ps5-2022", "Leviathan Axe"
        self.assertEqual(ex.export(args), [])
        args.find = "Blades of Chaos"
        item, = ex.export(args)
        self.assertEqual(item[3], "Káosz pengéi")

    def test_horizon_machine_keeps_work_source_and_regional_variant(self):
        args = options("horizon", "forbidden-west")
        args.find, args.term_sources = "Clawstrider", True
        item, = ex.export(args)
        self.assertTrue(item[-1][0]["url"].startswith("https://blog.de.playstation.com/"))
        args.edition = "forbidden-west-ps4-ps5"
        for args.locale, value in (("de-DE", "Krallenschreiter"), ("fr-FR", "Galop-griffe"),
                                   ("fr-CA", "Galop-griffes")):
            item, = ex.export(args)
            self.assertEqual(item[3], value)
            self.assertIn("/" + args.locale.lower() + "/", item[-1][0]["url"])

    def test_publisher_guide_preserves_regional_names(self):
        args = options("apex-legends", "apex-legends")
        args.edition, args.find = "apex-legends-ea-guide", "Rolling Thunder"
        args.term_sources = args.all_locales = True
        matches = {r[0]: r for r in ex.export(args)}
        self.assertEqual(matches["es"][4], "Retumbar del trueno")
        self.assertEqual(matches["es-MX"][4], "Trueno rodante")
        self.assertEqual(matches["ar"][4], "القذائف المنهالة")
        self.assertNotIn("nl", matches)
        self.assertEqual(matches["de"][-1][0]["surface"], "publisher_help_guide")
        args.edition = "original-release"
        self.assertEqual(ex.export(args), [])

    def test_zelda_publisher_confirmation_is_release_specific(self):
        args = options("the-legend-of-zelda", "tears-of-the-kingdom")
        args.edition, args.find, args.term_sources = "switch-2023", "Fuse", True
        item, = [r for r in ex.export(args) if r[2] == "ability:fuse"]
        self.assertEqual(item[1], "loc-de-game-fuse")
        self.assertEqual(item[3], "Synthese")
        self.assertEqual(item[-1][0]["surface"], "publisher_web_copy")
        self.assertTrue(item[-1][0]["url"].startswith("https://www.nintendo.com/de-de/"))
        args.edition = "switch2-2025"
        self.assertFalse(any(r[2] == "ability:fuse" for r in ex.export(args)))

    def test_equal_names_keep_course_and_region_separate(self):
        args = options("super-mario", "mario-kart-8", "de-AT")
        args.edition, args.find = "kart8-booster-course-pass", "Rainbow Road"
        args.term_sources = True
        matches = ex.export(args)
        self.assertEqual(len(matches), 2)
        self.assertEqual({r[3] for r in matches}, {"Regenbogen-Boulevard"})
        self.assertEqual({r[2] for r in matches},
                         {"term:mk8-booster-wave-3-course-8", "term:mk8-booster-wave-6-course-8"})
        self.assertTrue(all("/de-at/" in r[-1][0]["url"] for r in matches))
        self.assertEqual({r[-1][0]["reference"].split("/")[0] for r in matches}, {"wave3", "wave6"})
        args.edition = "mario-kart-8-deluxe"
        self.assertEqual(ex.export(args), [])

    def test_pve_guide_is_not_the_original_game(self):
        args = options("final-fantasy", "ff-xiv-a-realm-reborn", "de")
        args.edition, args.find, args.term_sources = "ff-xiv-job-guide", "Fast Blade", True
        item, = [r for r in ex.export(args) if r[2] == "term:ffxiv-pve-paladin-fast-blade"]
        self.assertEqual(item[3], "Vortexschnitt")
        self.assertEqual(item[4], [dict(surface="publisher_job_guide", reference="pve_action__01",
                                        url="https://de.finalfantasyxiv.com/jobguide/paladin/")])
        args.edition = "original-release"
        self.assertEqual(ex.export(args), [])
        args.work = "ff-xiv"
        self.assertEqual(ex.export(args), [])

    def test_shared_action_keeps_both_guide_references(self):
        args = options("final-fantasy", "ff-xiv-a-realm-reborn", "fr")
        args.edition, args.find, args.term_sources = "ff-xiv-job-guide", "Physick", True
        item, = ex.export(args)
        self.assertEqual(item[3], "Médecine")
        self.assertEqual({(s["url"], s["reference"]) for s in item[-1]}, {
            ("https://fr.finalfantasyxiv.com/jobguide/scholar/", "pve_action__03"),
            ("https://fr.finalfantasyxiv.com/jobguide/summoner/", "pve_action__04")})

    def test_find_sources_preserves_plain_rows_and_picks_the_edition(self):
        args = options("minecraft", "minecraft")
        args.edition, args.find = "minecraft-java", "item.minecraft.totem_of_undying"
        plain, = ex.export(args)
        self.assertEqual(len(plain), 4)
        args.term_sources = True
        enriched, = ex.export(args)
        self.assertEqual(enriched[:-1], plain)
        source, = enriched[-1]
        self.assertEqual(source["surface"], "published_game_language_file")
        self.assertEqual(source["reference"], args.find)
        self.assertTrue(source["url"].startswith("https://resources.download.minecraft.net/"))
        args.edition = "minecraft-bedrock"
        self.assertEqual(ex.export(args), [])

    def test_sources_across_locales_show_manual_references_only(self):
        args = options("monster-hunter", "iceborne")
        args.edition, args.find = "iceborne-steam", "Switch Axe"
        args.term_sources = args.all_locales = True
        matches = ex.export(args)
        de, = [r for r in matches if r[0] == "de"]
        self.assertEqual(de[-1], [dict(surface="game_manual", reference="art10",
                                        url="https://game.capcom.com/manual/MHW_PC/de/steam/page/8/1/")])
        self.assertTrue(all(r[1] == "term" for r in matches))
        args.all_locales, args.find = False, " "
        with self.assertRaisesRegex(ValueError, "nonempty"):
            ex.export(args)

    def test_term_sources_deduplicate_and_omit_notes(self):
        row = dict(id="sample", source=dict(url="https://example.org/glossary", notes="private"))
        label = dict(surface="publisher_web_copy", reference="term-2")
        self.assertEqual(ex.term_sources(row, [label, label]),
                         [dict(url="https://example.org/glossary", **label)])
        with self.assertRaisesRegex(ValueError, "without credentials"):
            ex.term_sources(row, [dict(source=dict(url="https://@example.org/glossary"))])

    def test_iceborne_manual_distinguishes_language_script_and_edition(self):
        args = options("monster-hunter", "iceborne")
        args.edition, args.find, args.all_locales = "iceborne-steam", "Switch Axe", True
        names = {r[0]: r[-1] for r in ex.export(args) if r[3] == "term:iceborne-weapon-switch-axe"}
        self.assertEqual(names["de"], "Morph-Axt")
        self.assertEqual(names["zh-Hans"], "斩斧")
        self.assertEqual(names["zh-Hant"], "斬擊斧")
        self.assertNotIn("zh-CN", names)
        args.edition = "iceborne-master-edition"
        self.assertEqual(ex.export(args), [])

    def test_pokemon_roster_extends_general_species_without_replacing_it(self):
        args = options("pokemon", "game-pokemon-unite")
        args.term = ["loc-species-charizard-de-game"]
        for args.work, url in (("game-pokemon-unite", "https://unite.pokemon.com/de-de/pokemon/"),
                               ("game-emerald", "https://www.pokemon.com/de/pokedex")):
            item, = ex.export(args)["layers"][0]["entries"]
            self.assertEqual(item["source"]["url"], url)
            self.assertEqual(item["check"]["value"], "Glurak")
        args.term = ["loc-de-de-unite-role-speedster"]
        for args.work in ("game-emerald", "anime-s01-indigo-league"):
            with self.assertRaisesRegex(ValueError, "another work"):
                ex.export(args)
        args.work = "game-pokemon-unite"
        item, = ex.export(args)["layers"][0]["entries"]
        self.assertEqual(item["check"]["value"], "Sprinter")

    def test_shared_space_marine_term_uses_selected_steam_source(self):
        args = options("warhammer", "space-marine")
        args.term = ["loc-de-de-space-marine-ground-pound"]
        for version, app in (("anniversary", "55150"), ("master-crafted", "3169520")):
            args.edition = "edition-space-marine-" + version
            item, = ex.export(args)["layers"][0]["entries"]
            self.assertEqual(item["check"]["value"], "Bodenramme")
            self.assertEqual(item["source"]["url"],
                             "https://steamcommunity.com/achievements/" + app + "?l=german")
        args.term = []
        args.locale, args.find = "ru", "SP_COMBAT_VOLUME_RANGED_KILL"
        self.assertEqual(ex.export(args), [])
        args.edition = "edition-space-marine-anniversary"
        self.assertTrue(ex.export(args))

    def test_companion_names_are_bound_to_language_and_work(self):
        args = options("warhammer", "rogue-trader", "fr")
        args.find = "Sister Argenta"
        args.all_locales = True
        names = {row[0]: row[-1] for row in ex.export(args) if row[3] == "character:sister-argenta"}
        self.assertEqual(names["de-DE"], "Schwester Argenta")
        self.assertEqual(names["zh"], "阿洁塔修女")
        self.assertEqual(names["es"], "Hermana Argenta")
        self.assertEqual(names["fr"], "Sœur Argenta")
        args.all_locales, args.find = False, None
        args.term = ["loc-fr-game-fortyk-sister-argenta"]
        item, = ex.export(args)["layers"][0]["entries"]
        self.assertEqual(item["source"]["url"], "https://roguetrader.owlcat.games/fr")
        args.work = "darktide"
        with self.assertRaisesRegex(ValueError, "another work"):
            ex.export(args)

    def test_difficulty_search_preserves_chinese_variants(self):
        args = options("warhammer", "realms-of-ruin")
        args.edition, args.find = "realms-of-ruin-steam", "CompleteCampaignLorekeeper"
        args.all_locales = True
        names = {row[0]: row[-1] for row in ex.export(args)
                 if row[3] == "term:realms-of-ruin-difficulty-lorekeeper"}
        self.assertEqual(names["zh-CN"], "史官")
        self.assertEqual(names["zh-TW"], "博學者")
        self.assertEqual(names["de-DE"], "Wissenshüter")
        args.edition = "original-release"
        self.assertEqual(ex.export(args), [])

    def test_title_only_offer_does_not_imply_audio(self):
        args = options("warcraft", "warcraft-film-2016", "es-MX")
        args.edition = "warcraft-film-2016-apple-tv-mx"
        args.apple_tv_offer = "mx:umc.cmc.1k3uinmr0uawjpnt7qa1kln6v"
        args.localization_line = "screen-publicity"
        args.find = "Warcraft"
        row, = ex.export(args)
        self.assertEqual(row[-1], "Warcraft: El primer encuentro de dos mundos")
        args.find = "voice"
        self.assertEqual(ex.export(args), [])
        args.find = None
        args.voice = ["audio-" + args.edition]
        with self.assertRaisesRegex(ValueError, "--find voice"):
            ex.export(args)

    def test_missing_selection_points_to_discovery(self):
        for kind in ("term", "fact", "voice"):
            args = options()
            setattr(args, kind, ["missing-id"])
            with self.assertRaisesRegex(ValueError, "--find"):
                ex.export(args)

    def test_warcraft_film_citation_follows_offer(self):
        args = options("warcraft", "warcraft-film-2016")
        args.localization_line = "screen-publicity"
        args.term = ["loc-de-de-warcraft-film-title"]
        for args.edition, host in (("original-release", "worldofwarcraft.blizzard.com"),
                                   ("warcraft-film-2016-apple-tv-de", "tv.apple.com")):
            item, = ex.export(args)["layers"][0]["entries"]
            self.assertTrue(item["source"]["url"].startswith("https://" + host + "/"))
            self.assertEqual(item["check"]["value"], "Warcraft: The Beginning")

    def test_redirected_locale_does_not_supply_terms(self):
        args = options("minecraft", "minecraft")
        with TemporaryDirectory() as tmp:
            args.root = Path(tmp)
            translations = args.root / "localization"
            translations.mkdir()
            outside = args.root / "outside"
            outside.mkdir()
            (outside / "game-l10n.json").write_bytes(b"{}")
            try:
                (translations / "de-DE").symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(str(error))
            with self.assertRaisesRegex(ValueError, "redirected"):
                ex.localized_entries(args, "", discover=True)

    def test_find_across_locales_preserves_edition_and_ids(self):
        args = options("minecraft", "minecraft")
        args.edition, args.find = "minecraft-java", "item.minecraft.totem_of_undying"
        one = ex.export(args)
        args.all_locales = True
        matches = ex.export(args)
        self.assertEqual([row[1:] for row in matches if row[0] == "de-DE"], one)
        self.assertEqual(args.locale, "de-DE")
        locales = [row[0] for row in matches]
        self.assertGreater(len(locales), 100)
        self.assertEqual(locales, sorted(set(locales)))
        self.assertTrue(all(row[1] == "term" and row[3] == "term:mc-item-totem" for row in matches))
        args.edition = "minecraft-bedrock"
        self.assertEqual(ex.export(args), [])
        args.find = "item.ender_pearl.name"
        self.assertIn("fr-CA", [row[0] for row in ex.export(args)])

    def test_all_locales_requires_a_term_search(self):
        args = options("minecraft", "minecraft")
        args.edition, args.all_locales = "minecraft-java", True
        for args.find in (None, "", "   "):
            with self.assertRaisesRegex(ValueError, "nonempty"):
                ex.export(args)
        args.find = "voice"
        self.assertEqual(ex.export(args), [])
        args.steam_app = "1234"
        with self.assertRaisesRegex(ValueError, "store selections"):
            ex.export(args)

    def test_all_locales_requires_explicit_film_line(self):
        args = options("warcraft", "warcraft-film-2016")
        args.find, args.all_locales, args.localization_line = "Warcraft", True, None
        with self.assertRaisesRegex(ValueError, "localization line"):
            ex.export(args)
        args.localization_line = "screen-publicity"
        self.assertGreaterEqual(len(ex.export(args)), 7)
        args.localization_line = "game-l10n"
        self.assertEqual(ex.export(args), [])

    def test_java_script_and_language_codes_remain_distinct(self):
        for locale, expected in (("be-BY", "Варштат"), ("be-Latn-BY", "Varštat"),
                                 ("nb-NO", "Arbeidsbenk"), ("nn-NO", "Emningsbord"),
                                 ("kn-IN", "ಕ್ರಾಫ್ಟಿಂಗ್ ಟೇಬಲ್"), ("bar-AT", "Werkbonk"),
                                 ("sr-Cyrl-RS", "Занатски сто"), ("sr-Latn-RS", "Zanatski sto"),
                                 ("ca-ES-valencia", "Taula de manufactures")):
            with self.subTest(locale=locale):
                args = options("minecraft", "minecraft", locale)
                args.edition = "minecraft-java"
                args.find = "block.minecraft.crafting_table"
                row, = ex.export(args)
                self.assertEqual(row[3], expected)
                args.find = None
                args.term = [row[1]]
                bundle = ex.export(args)
                self.assertFalse(packet(bundle, "de-DE")["entries"])

    def test_java_bedrock_reference_matches_selected_edition(self):
        for edition, key, wrong, domain in (
            ("minecraft-java", "item.minecraft.totem_of_undying", "item.totem.name",
             "https://resources.download.minecraft.net/"),
            ("minecraft-bedrock", "item.totem.name", "item.minecraft.totem_of_undying",
             "https://github.com/Mojang/bedrock-samples/"),
        ):
            with self.subTest(edition=edition):
                args = options("minecraft", "minecraft", "de-DE")
                args.edition = edition
                args.find = key
                row, = ex.export(args)
                self.assertEqual(row[3], "Totem der Unsterblichkeit")
                args.find = wrong
                self.assertFalse(list(ex.export(args)))
                args.find = None
                args.term = [row[1]]
                bundle = ex.export(args)
                self.assertTrue(bundle["layers"][0]["entries"][0]["source"]["url"].startswith(domain))

    def test_java_and_bedrock_can_differ_for_a_shared_item(self):
        for edition, expected in (("minecraft-java", "Manzana dorada"),
                                  ("minecraft-bedrock", "Manzana de oro")):
            args = options("minecraft", "minecraft", "es-ES")
            args.edition = edition
            args.find = "Golden Apple"
            row, = ex.export(args)
            self.assertEqual(row[3], expected)

    def test_anniversary_audio_does_not_cross_remasters(self):
        for work, edition, app, other, language, state in (
            ("space-marine", "edition-space-marine-anniversary", "55150", "3169520", "ru", "present"),
            ("dawn-of-war", "edition-dawn-of-war-anniversary-classic", "4570", "3556750", "ru", "absent"),
            ("dawn-of-war-2", "edition-dawn-of-war-2-anniversary-classic", "15620", "4570", "ru", "present"),
        ):
            with self.subTest(work=work):
                args = options("warhammer", work, language)
                args.edition = edition
                args.steam_app = app
                args.find = "voice"
                result, = [e for e in ex.export(args) if e[0] == "voice"]
                self.assertEqual(result[3], state)
                args.steam_app = other
                self.assertFalse(any(e[0] == "voice" for e in ex.export(args)))

    def test_apple_table_requires_complete_offer_evidence(self):
        args = options("minecraft", "a-minecraft-movie", "de-DE")
        args.edition = "a-minecraft-movie-apple-tv-de"
        args.apple_tv_offer = "de:umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"
        args.localization_line = "film-l10n"
        doc, _ = ex.lookup(args.root, "bibles/minecraft/works/a-minecraft-movie.json")
        edition = ex.chosen_edition(args, "bibles/minecraft", doc["work"])
        row, = [e for e in doc["entries"] if e["id"] == "audio-" + args.edition]
        for flags in (None, {}, {"audio": True}, {"audio": 1, "subtitles": True},
                      {"audio": True, "subtitles": True, "interface": False}):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                ex.voice_entry({**row, "languages": {"de-DE": flags}}, {"revision": "1"}, args, edition)
        with self.assertRaises(ValueError):
            ex.voice_entry(row, {"revision": "1"}, args, {**edition, "platforms": "Fake Apple TV"})
        with self.assertRaises(ValueError):
            ex.voice_entry({**row, "source": {"url": "https://tv.apple.com/us/movie/a-minecraft-movie/"
                                              "umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"}},
                           {"revision": "1"}, args, edition)

    def test_apple_table_binds_country_and_audio_separately(self):
        for country, state, tracks in (("us", "absent", ["subtitles"]),
                                       ("de", "present", ["audio", "subtitles"])):
            with self.subTest(country=country):
                args = options("minecraft", "a-minecraft-movie", "de-DE")
                args.localization_line = "film-l10n"
                args.edition = "a-minecraft-movie-apple-tv-" + country
                args.apple_tv_offer = country + ":umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"
                args.voice = ["audio-" + args.edition]
                item, = packet(ex.export(args), args.locale)["entries"]
                self.assertEqual(item["value"]["state"], state)
                self.assertEqual(item["value"]["tracks"], tracks)
                args.apple_tv_offer = "fr:umc.cmc.1od4a1ayyjqn43uz8fel7ei5e"
                with self.assertRaises(ValueError):
                    ex.export(args)
                args.voice = []
                args.find = "voice"
                self.assertFalse(list(ex.export(args)))

    def test_bedrock_sample_preserves_regional_names(self):
        for loc, ref, expected in (
            ("es-ES", "entity.warden.name", "Custodio"),
            ("es-MX", "entity.warden.name", "Guardia"),
            ("pt-BR", "item.golden_apple.name", "Maçã Dourada"),
            ("pt-PT", "item.golden_apple.name", "Maçã de Ouro"),
            ("fr-FR", "item.ender_pearl.name", "Perle de l'End"),
            ("fr-CA", "item.ender_pearl.name", "Perle de l'Ender"),
        ):
            with self.subTest(locale=loc):
                args = options("minecraft", "minecraft", loc)
                args.edition = "minecraft-bedrock"
                args.find = ref
                result, = ex.export(args)
                self.assertEqual(result[3], expected)
                args.edition = "minecraft-java"
                self.assertFalse(list(ex.export(args)))

    def test_shared_class_uses_selected_publisher_page(self):
        for game, edition, url in (
            ("world-of-warcraft", "wow-modern", "https://worldofwarcraft.blizzard.com/de-de/game/classes"),
            ("hearthstone", "original-release", "https://hearthstone.blizzard.com/de-de/heroes"),
        ):
            with self.subTest(game=game):
                args = options("warcraft", game, "de-DE")
                args.edition = edition
                args.term = ["loc-de-de-wow-class-mage"]
                bundle = ex.export(args)
                self.assertEqual(bundle["layers"][0]["entries"][0]["source"]["url"], url)
                row, = packet(bundle, "de-DE")["entries"]
                self.assertEqual(row["check"]["value"], "Magier")
        args = options("warcraft", "world-of-warcraft", "de-DE")
        args.edition = "original-release"
        args.term = ["loc-de-de-wow-class-mage"]
        with self.assertRaisesRegex(ValueError, "no attestation"):
            ex.export(args)

    def test_class_capitalization_follows_game(self):
        for work, edition, label in (
            ("world-of-warcraft", "wow-modern", "Caballero de la muerte"),
            ("hearthstone", "original-release", "Caballero de la Muerte"),
        ):
            with self.subTest(work=work):
                args = options("warcraft", work, "es-MX")
                args.edition = edition
                args.find = "Death Knight"
                result, = [e for e in ex.export(args) if e[2] == "term:wow-class-death-knight"]
                self.assertEqual(result[3], label)

    def test_warcraft_catalog_and_film_are_separate(self):
        args = options("warcraft", "warcraft-film-2016", "de-DE")
        args.edition = "original-release"
        args.localization_line = "screen-publicity"
        args.find = "Warcraft"
        row, = ex.export(args)
        self.assertEqual(row[3], "Warcraft: The Beginning")
        args.work = "world-of-warcraft"
        args.edition = "wow-modern"
        self.assertFalse(list(ex.export(args)))
        args.localization_line = "game-l10n"
        args.find = "Mage"
        result, = ex.export(args)
        self.assertEqual(result[3], "Magier")
        args.edition = "original-release"
        self.assertFalse(list(ex.export(args)))

    def test_warcraft_timeline_title_stays_with_its_expansion(self):
        args = options("warcraft", "wow-midnight", "es-ES")
        args.edition = "original-release"
        args.localization_line = "game-catalog"
        args.find = "Midnight"
        row, = ex.export(args)
        self.assertEqual(row[3], "Medianoche")
        args.work = "wow-dragonflight"
        self.assertFalse(list(ex.export(args)))

    def test_publisher_locale_does_not_imply_store_locale(self):
        args = options("overwatch", "overwatch-steam", "es-MX")
        args.edition = "overwatch-steam-steam"
        args.steam_app = "2357570"
        args.find = "Soldier: 76"
        result, = [e for e in ex.export(args) if e[2] == "character:soldier-76"]
        self.assertEqual(result[3], "Soldado: 76")
        args.find = "voice"
        self.assertFalse(any(e[0] == "voice" for e in ex.export(args)))
        args.locale = "es-419"
        args.localization_line = None
        self.assertEqual(len([e for e in ex.export(args) if e[0] == "voice"]), 1)
        args.locale = "de-DE"
        self.assertEqual(len([e for e in ex.export(args) if e[0] == "voice"]), 1)

    def test_island_labels_are_scoped_to_frontiers(self):
        for locale, label in (("ja-JP", "クロノス島"), ("zh-CN", "克洛诺斯岛"), ("zh-TW", "克洛諾斯島")):
            with self.subTest(locale=locale):
                args = options("sonic", "game-sonic-frontiers", locale)
                args.edition = "game-sonic-frontiers-steam"
                args.find = "Kronos Island"
                result = [r for r in ex.export(args) if r[2] == "term:game-sonic-frontiers-kronos-island"]
                self.assertEqual([r[3] for r in result], [label])
                args.edition = "edition-sonic-frontiers-definitive"
                self.assertFalse(any("kronos-island" in r[1] for r in ex.export(args)))

    def test_remastered_achievement_excludes_original(self):
        args = options("the-witcher", "witcher-3", "de-DE")
        args.edition = "witcher-3-remastered-steam"
        args.find = "BUTCHER_OF_BLAVIKEN"
        row, = ex.export(args)
        self.assertEqual(row[3], "Schlächter von Blaviken")
        args.edition = "witcher-3-original"
        self.assertFalse(list(ex.export(args)))

    def test_publisher_resource_key_is_game_specific(self):
        for locale, name in (("de-DE", "Blitz"), ("zh-CN", "闪现"), ("zh-TW", "閃現")):
            with self.subTest(locale=locale):
                args = options("arcane-league-of-legends", "league-of-legends", locale)
                args.edition = "lol-windows"
                args.find = "data.SummonerFlash.name"
                item, = ex.export(args)
                self.assertEqual(item[2:], ["term:lol-spell-flash", name])
                args = options("arcane-league-of-legends", "arcane-season-1", locale)
                args.find = "data.SummonerFlash.name"
                self.assertFalse(list(ex.export(args)))
        args = options("arcane-league-of-legends", "league-of-legends", "th-TH")
        args.edition = "lol-windows"
        args.find = "data.SummonerFlash.name"
        self.assertFalse(list(ex.export(args)))

    def test_interface_only_and_full_audio_are_independent(self):
        for franchise, game, app, locale, tracks in (
            ("stardew-valley", "stardew-valley", "413150", "hu-HU", ["interface"]),
            ("warhammer", "mechanicus", "673880", "de-DE", ["interface", "subtitles"]),
            ("warhammer", "boltgun", "2005010", "en", ["interface", "audio", "subtitles"]),
        ):
            with self.subTest(game=game):
                args = options(franchise, game, locale)
                args.edition = game + "-steam"
                args.steam_app = app
                args.voice = ["audio-" + args.edition]
                result, = packet(ex.export(args), locale)["entries"]
                self.assertEqual(result["value"]["tracks"], tracks)
                expected = "present" if "audio" in tracks else "absent"
                self.assertEqual(result["value"]["state"], expected)

    def test_linux_manual_does_not_bind_windows_edition(self):
        args = options("warhammer", "total-war-warhammer", "pl")
        args.edition = "total-war-warhammer-linux"
        args.find = "The Underway"
        args.term_sources = True
        result, = ex.export(args)
        self.assertEqual(result[3], "Podziemna Droga")
        self.assertEqual(result[-1][0]["surface"], "game_manual")
        args.edition = "total-war-warhammer-steam"
        achievement, = ex.export(args)
        self.assertEqual(achievement[-1][0]["surface"], "published_game_achievement")
        self.assertEqual(achievement[-1][0]["reference"], "WH_ACHIEVEMENT_WIN_5_CAMPAIGN_UNDERWAY_BATTLES")
        args.find = result[2]
        self.assertFalse(list(ex.export(args)))

    def test_manual_name_and_store_name_remain_work_specific(self):
        for work, edition, target in (
            ("dawn-of-war-2", "edition-dawn-of-war-2-anniversary-classic", "Cybot"),
            ("space-marine-2", "space-marine-2-steam", "Dreadnought"),
        ):
            with self.subTest(work=work):
                args = options("warhammer", work, "de-DE")
                args.edition = edition
                args.find = "Dreadnought"
                result, = ex.export(args)
                self.assertEqual(result[2:], ["term:fortyk-dreadnought", target])
                args.find = None
                args.term = [result[1]]
                item, = packet(ex.export(args), "de-DE")["entries"]
                self.assertEqual(item["check"]["value"], target)

    def test_installed_bridge_key_keeps_game_and_platform(self):
        args = options("half-life-portal", "bridge-constructor-portal", "de-DE")
        args.edition = "bridge-constructor-portal-steam"
        args.find = "LC_LO_RepulsionGel"
        row, = ex.export(args)
        self.assertEqual(row[3], "Rückstoßgel")
        args.find = None
        args.term = [row[1]]
        parsed, = packet(ex.export(args), "de-DE")["entries"]
        self.assertEqual(parsed["check"]["value"], row[3])
        args.edition = "bridge-nintendo-switch"
        with self.assertRaises(ValueError):
            ex.export(args)
        for work, locale in (("portal-2", "de-DE"), ("bridge-constructor-portal", "pt-BR")):
            args = options("half-life-portal", work, locale)
            args.edition = work + "-steam"
            args.find = "LC_LO_RepulsionGel"
            self.assertFalse(list(ex.export(args)))

    def test_find_achievement_key_for_selected_game(self):
        for locale in ("de-DE", "es-419", "pt-PT", "pt-BR", "zh-TW", "uk"):
            with self.subTest(locale=locale):
                args = options("half-life-portal", "portal-2", locale)
                args.edition = "portal-2-steam"
                args.find = "ach.blue_gel"
                row, = list(ex.export(args))
                self.assertEqual(row[:2], ["term", f"loc-{locale.lower()}-portal-2-ach-blue-gel"])
                args.edition = "portal2-switch"
                self.assertFalse(list(ex.export(args)))
        args = options("half-life-portal", "portal-2", "th")
        args.edition = "portal-2-steam"
        args.find = "ACH.BLUE_GEL"
        self.assertFalse(list(ex.export(args)))

    def test_champion_name_and_title_stay_distinct(self):
        for locale, name, title in (("zh-CN", "金克丝", "暴走萝莉"),
                                    ("zh-TW", "吉茵珂絲", "暴走重砲"),
                                    ("zh-MY", "吉茵珂丝", "暴走重炮")):
            with self.subTest(locale=locale):
                args = options("arcane-league-of-legends", "league-of-legends", locale)
                args.edition, args.find = "lol-windows", "Jinx"
                terms = {item[2]: item[3] for item in ex.export(args) if item[0] == "term"}
                self.assertEqual(terms["character:jinx"], name)
                self.assertEqual(terms["term:lol-title-jinx"], title)
                args.work, args.edition = "arcane-season-1", "original-release"
                self.assertFalse(any("-lol-" in item[1] for item in ex.export(args)))

    def test_regional_title_case_is_not_normalized(self):
        for locale, expected in (("es-ES", "La Bala Perdida"), ("es-MX", "la Bala Perdida")):
            args = options("arcane-league-of-legends", "league-of-legends", locale)
            args.edition = "lol-macos"
            args.term = [f"loc-{locale.lower()}-lol-jinx-title"]
            item, = ex.export(args)["layers"][0]["entries"]
            self.assertEqual(item["check"]["value"], expected)
            args.edition = "original-release"
            with self.assertRaises(ValueError):
                ex.export(args)

    def test_find_game_label_by_source_or_localized_key(self):
        args = options("stardew-valley", "stardew-valley")
        args.edition = "stardew-valley-steam"
        result = ["term", "de-de-sv-tools-wateringcan-name", "term:sv-tools-wateringcan-name", "Gießkanne"]
        for query in ("Watering Can", "WateringCan_Name", "GIESSKANNE"):
            with self.subTest(query=query):
                args.find = query
                self.assertIn(result, ex.export(args))
        args.edition = "original-release"
        self.assertNotIn(result, ex.export(args))

    def test_same_translation_keeps_distinct_game_keys(self):
        args = options("stardew-valley", "stardew-valley", "hu-HU")
        args.edition = "stardew-valley-steam"
        args.find = "Ista\u0301llo\u0301"
        hits = [row for row in ex.export(args) if row[-1] == "Istálló"]
        self.assertEqual({row[2] for row in hits}, {"term:sv-buildings-barn-name", "term:sv-buildings-stable-name"})
        args.find = None
        args.term = [hit[1] for hit in hits]
        self.assertEqual(len(ex.export(args)["layers"][0]["entries"]), 2)

    def test_store_columns_and_app_identity(self):
        for work, edition, app, voice, tracks in (
            ("dawn-of-war-3", "dawn-of-war-3-steam", "285190", "audio-dawn-of-war-3",
             ["interface", "subtitles"]),
            ("dawn-of-war-4", "dawn-of-war-4-steam", "2272360", "audio-dawn-of-war-4",
             ["interface", "subtitles"]),
            ("soul-arena", "edition-soul-arena-steam-master", "1606130", "audio-soul-arena-master",
             ["interface", "audio"]),
        ):
            with self.subTest(work=work):
                args = options("warhammer", work)
                args.edition, args.steam_app, args.voice = edition, app, [voice]
                item, = ex.export(args)["layers"][0]["entries"]
                self.assertEqual(item["value"]["tracks"], tracks)
                self.assertEqual(item["value"]["state"], "present" if "audio" in tracks else "absent")

    def test_conflicting_audio_listings_do_not_collapse(self):
        from unittest.mock import patch
        args = options("warhammer", "space-marine-2")
        args.steam_app = "2183900"
        args.edition = "space-marine-2-steam"
        path = "bibles/warhammer/works/space-marine-2.json"
        doc, digest = ex.lookup(args.root, path)
        row = next(r for r in doc["entries"] if r["id"] == "audio-space-marine-2")
        row["languages"]["de-DE"]["full_audio"] = False
        lookup = ex.lookup
        with patch.object(ex, "lookup", lambda root, key: (doc, digest) if key == path else lookup(root, key)):
            args.find = "voice"
            self.assertCountEqual([v[-1] for v in ex.export(args) if v[0] == "voice"], ["present", "absent"])

    def test_unverified_regional_pack_stays_unknown(self):
        args = options("metal-gear", "metal-gear-solid")
        args.steam_app = "2131630"
        args.edition = "edition-metal-gear-solid-master-collection-vol-1"
        args.voice = ["voice-evidence-de-metal-gear-solid-master-collection-steam"]
        entry, = ex.export(args)["layers"][0]["entries"]
        self.assertEqual(entry["value"]["state"], "unknown")
        self.assertNotIn("audio", entry["value"]["tracks"])
        self.assertIn("note_en", entry["value"])

    def test_voice_lookup_deduplicates_only_equivalent_evidence(self):
        args = options("warhammer", "space-marine-2")
        args.steam_app = "2183900"
        args.edition = "space-marine-2-steam"
        args.find = "voice"
        matches = [item for item in ex.export(args) if item[0] == "voice"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0][2:], ["de-DE", "present"])
        args.find = "voice-evidence-de"
        self.assertIn("voice-evidence-de-space-marine-2-steam-2183900", ex.export(args)[0])
        args.find = None
        args.voice = ["audio-space-marine-2", "voice-evidence-de-space-marine-2-steam-2183900"]
        with self.assertRaisesRegex(ValueError, "one voice"):
            ex.export(args)

    def test_find_matches_exportable_voice(self):
        args = options("warhammer", "space-marine-2", "es-419")
        args.edition = "space-marine-2-steam"
        args.steam_app = "2183900"
        args.find = "voice"
        self.assertIn(["voice", "audio-space-marine-2", "es-419", "absent"], ex.export(args))
        for field, value in (("edition", "original-release"), ("steam_app", "55150"),
                             ("locale", "es"), ("localization_line", "book")):
            with self.subTest(field=field):
                changed = Namespace(**vars(args))
                setattr(changed, field, value)
                self.assertFalse([row for row in ex.export(changed) if row[0] == "voice"])

    def test_steam_language_table(self):
        for locale, state in (("ja-JP", "present"), ("es-ES", "present"), ("es-419", "absent"),
                              ("zh-CN", "present"), ("zh-TW", "absent"), ("th", "absent")):
            with self.subTest(locale=locale):
                args = options("warhammer", "space-marine-2", locale)
                args.edition = "space-marine-2-steam"
                args.steam_app = "2183900"
                args.voice = ["audio-space-marine-2"]
                bundle = ex.export(args)
                entry, = bundle["layers"][0]["entries"]
                self.assertEqual(entry["value"]["state"], state)
                self.assertEqual("audio" in entry["value"]["tracks"], state == "present")
                self.assertIn("subtitles", entry["value"]["tracks"])
                if sdk:
                    self.assertEqual(len(packet(bundle, locale)["entries"]), 1)
                args.steam_app = "55150"
                with self.assertRaises(ValueError):
                    ex.export(args)

    def test_store_table_requires_confirmed_columns(self):
        args = options("warhammer", "space-marine-2", "ja-JP")
        args.steam_app = "2183900"
        args.edition = "space-marine-2-steam"
        document, digest = ex.lookup(args.root, "bibles/warhammer/works/space-marine-2.json")
        edition = ex.chosen_edition(args, "bibles/warhammer", document["work"])
        row = next(r for r in document["entries"] if r["id"] == "audio-space-marine-2")
        for value in (None, {}, {"full_audio": 0}, {"full_audio": "false"}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ex.voice_entry({**row, "languages": {"ja-JP": value}}, {"revision": "1"}, args, edition)

    def test_alternate_operations_citations(self):
        args = options("warhammer", "space-marine-2")
        args.term = ["loc-game-fortyk-operations", "loc-game-fortyk-operations-achievement"]
        with self.assertRaisesRegex(ValueError, "one spelling"):
            ex.export(args)

    @unittest.skipUnless(sdk, "Requires the SAID SDK")
    def test_achievement_locale_and_edition(self):
        for locale, language in (("es-ES", "spanish"), ("es-419", "latam"),
                                 ("zh-CN", "schinese"), ("zh-TW", "tchinese"),
                                 ("ja-JP", "japanese"), ("cs", "czech")):
            with self.subTest(locale=locale):
                args = options("warhammer", "boltgun", locale)
                args.edition = "boltgun-steam"
                args.term = [f"loc-{locale.lower()}-boltgun-ach-complete-difficulty-hard"]
                bundle = ex.export(args)
                item, = packet(bundle, locale)["entries"]
                self.assertEqual(item["id"], args.term[0])
                self.assertEqual(bundle["layers"][0]["entries"][0]["source"]["url"],
                                 f"https://steamcommunity.com/achievements/2005010?l={language}")
                self.assertFalse(packet(bundle, "de-DE")["entries"])
                args.edition = "original-release"
                with self.assertRaisesRegex(ValueError, "another edition"):
                    ex.export(args)

    def test_translated_achievement_identity(self):
        targets = {}
        for locale in ("zh-CN", "zh-TW"):
            args = options("warhammer", "boltgun", locale)
            args.edition = "boltgun-steam"
            args.term = [f"loc-{locale.lower()}-boltgun-ach-complete-difficulty-easy"]
            entry, = ex.export(args)["layers"][0]["entries"]
            self.assertEqual(entry["subject"], "term:boltgun-ach-complete-difficulty-easy")
            targets[locale] = entry["check"]["value"]
        self.assertEqual(targets, {"zh-CN": "帝皇保护", "zh-TW": "帝皇庇佑"})

    def test_franchise_title_sources(self):
        from repository import franchise_title
        root = json.loads((ex.ROOT / "bibles/warhammer/franchise.json").read_bytes())
        self.assertEqual(franchise_title(root, "warhammer"), "Warhammer")
        self.assertIsNone(franchise_title(root, "other"))
        root["layer"].update(status="confirmed", evidence="source_backed", label_en="Other",
                             source={"ref": "test"})
        self.assertIsNone(franchise_title(root, "warhammer"))
        root["franchise"] = {"title_en": "Explicit"}
        self.assertEqual(franchise_title(root, "warhammer"), "Explicit")

    def test_edition_specific_attestation(self):
        args = options("warhammer", "dawn-of-war-2")
        args.term = ["loc-game-fortyk-tyranids"]
        with self.assertRaisesRegex(ValueError, "attestation"):
            ex.export(args)
        args.edition = "edition-dawn-of-war-2-anniversary-classic"
        entry, = ex.export(args)["layers"][0]["entries"]
        self.assertIn("feralinteractive.com/de/manuals/", entry["source"]["url"])

    def test_scoped_store_sources(self):
        for work, app, term, target in (
            ("boltgun", "2005010", "forge-world", "Fabrikwelt"),
            ("battlesector", "1295500", "tyranids", "Tyraniden"),
            ("mechanicus", "673880", "adeptus-mechanicus", "Adeptus Mechanicus"),
            ("space-marine", "55150", "forge-world", "Fabrikwelt"),
        ):
            with self.subTest(work=work):
                args = options("warhammer", work)
                args.term = ["loc-game-fortyk-" + term]
                entry, = ex.export(args)["layers"][0]["entries"]
                self.assertEqual(entry["source"]["url"], f"https://store.steampowered.com/app/{app}/?l=german")
                self.assertEqual(entry["check"]["value"], target)

    def test_separate_warhammer_games(self):
        args = options("warhammer", "boltgun")
        args.term = ["loc-game-fortyk-bolter"]
        with self.assertRaisesRegex(ValueError, "another work"):
            ex.export(args)

    def test_store_voice_scope(self):
        for work, app in (("mechanicus", "673880"), ("battlesector", "1295500"), ("boltgun", "2005010")):
            with self.subTest(work=work):
                args = options("warhammer", work)
                args.edition = work + "-steam"
                args.steam_app = app
                args.voice = [f"voice-evidence-de-{work}-steam-{app}"]
                entry, = ex.export(args)["layers"][0]["entries"]
                self.assertEqual(entry["value"]["state"], "absent")
                self.assertEqual(entry["value"]["scope"]["store_app_id"], app)
                args.steam_app = "55150"
                with self.assertRaisesRegex(ValueError, "matching Steam App ID"):
                    ex.export(args)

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
