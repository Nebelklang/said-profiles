"""Synthetic fixtures only. JSON passage from Profiles CLI into the work reader."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import bible_titles
from bible_scope import editions
from export_bible_context import _check_transfer


class Transfer(unittest.TestCase):
    def setUp(self):
        self.a = dict(franchises=["demo"], medium="game", continuities=["old", "new"], lines=["x", "y"])
        self.b = dict(self.a, continuities=["new"])

    def test_intersection(self):
        _check_transfer("demo", self.a, self.b, {}, {"continuities": ["new"]})
        _check_transfer("demo", self.a, self.b, {"continuities": "new"}, {})
        for layer, term in [({}, {"continuities": ["old"]}), ({"continuities": ["old"]}, {}),
                            ({"lines": ["x"]}, {"lines": ["y"]}), ({}, {"lines": []}),
                            ({}, {"continuities": "new"})]:
            with self.assertRaises(ValueError):
                _check_transfer("demo", self.a, self.b, layer, term)

    def test_reboot_and_crossover(self):
        for delta in [{"medium": "film"}, {"franchises": ["other"]}, {"continuities": ["reboot"]}]:
            with self.assertRaises(ValueError):
                _check_transfer("demo", self.a, dict(self.b, **delta), {}, {})

    def test_unrestricted_lines(self):
        _check_transfer("demo", self.a, dict(self.b, lines=["z"]), {}, {})
        with self.assertRaises(ValueError):
            _check_transfer("demo", self.a, dict(self.b, lines=["z"]), {}, {"lines": ["x"]})

    def test_title_roundtrip(self):
        aliases = ["Le café", "東京", "서울", "海灣", "海湾", "İzmir", "مرفأ", "São Tomé"]
        work = dict(self.b, id="demo", title_en="Port", aliases=aliases, year=2020,
                    editions=[dict(id="p", title_en="Édition", status="confirmed", year=2021,
                                   evidence="source_backed", source={"url": "https://example.invalid/p"})])
        obj = dict(schema="said.bible.layer.v1", work=work, entries=[],
                   layer=dict(level="work", id="work-demo", revision=1))
        raw = json.dumps(obj, ensure_ascii=False).encode()
        record = dict(id="bible:demo:work-demo", path="bibles/demo/works/demo.json", kind="bible",
                      sha256=hashlib.sha256(raw).hexdigest(),
                      work=dict(title="Port", aliases=aliases, year=2020, medium="game",
                                continuities=["new"], editions={"p": "Édition"}))
        data = json.dumps(dict(schema="said.profiles.index.v2", profiles=[record]), ensure_ascii=False)
        for name in ("Le cafe", "Izmir", "Sao Tome", "海"):
            self.assertEqual(bible_titles.resolve(json.loads(data), name)["status"], "missing")
        for name in aliases + ["Le cafe\u0301"]:
            stdin = io.TextIOWrapper(io.BytesIO(data.encode()))
            out = io.StringIO()
            args = ["titles", name, "--edition-title", "E\u0301dition"]
            with patch.object(sys, "argv", args), patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(out):
                self.assertEqual(bible_titles.main(), 0)
            hit, = json.loads(out.getvalue().encode())["matches"]
            self.assertEqual(hit["matched"], [["alias", "Le café" if name.endswith("\u0301") else name]])
            self.assertEqual(editions(hit, raw, release_year=2021)["status"], "unique")
            with self.assertRaises(ValueError):
                editions(dict(hit, matched=[["alias", "Unsupported"]]), raw)
            with self.assertRaises(ValueError):
                editions(hit, raw + b" ")


    def test_external_editions(self):
        from export_bible_context import _edition_record, _edition_ref
        row = dict(kind="edition", status="confirmed", evidence="source_backed", subject={"id": "edition:cut"}, scope={"works": ["w"]})
        for ref in ["cut", "edition:cut", {"id": "cut"}]:
            self.assertEqual(_edition_ref([ref], "cut"), ref)
        for refs in [[], ["edition:other"], ["cut", "edition:cut"], ["cut", {"id": "cut"}]]:
            with self.assertRaises(ValueError):
                _edition_ref(refs, "cut")
        plain = dict(row, subject={"id": "cut"})
        for entry in [row, plain]:
            self.assertEqual(_edition_record([entry], "cut", "w"), entry)
        for rows in [[], [row, plain], [dict(row, status="candidate")], [dict(row, scope={"works": "wrong"})],
                     [dict(row, scope={"works": ["other"]})], [dict(row, kind="voice_edition")]]:
            with self.assertRaises(ValueError):
                _edition_record(rows, "cut", "w")


class SdkRoundtrip(unittest.TestCase):
    def test_selected_work_facts(self):
        from test_bible_context import options, sdk, ex
        from test_bible_cues import WORKS
        from test_bible_scope import GTA
        if sdk is None:
            self.skipTest("Requires installed SAID SDK")
        for path in WORKS + ["bibles/" + GTA + ".json"]:
            with self.subTest(path=path):
                data = (ex.ROOT / path).read_bytes()
                doc = json.loads(data)
                args = options(path.split("/")[1], doc["work"]["id"])
                selected = {r["id"]: r for r in doc["entries"] if r.get("address_cues") or
                            (r.get("subject", {}).get("type") == "character" and r.get("text_en")
                             and r["kind"] == "world_fact" and r["status"] == "confirmed"
                             and (not r.get("revealed_in") or r.get("public_profile")))}
                self.assertTrue(selected)
                args.fact = list(selected)
                bundle = json.loads(ex.blob(ex.export(args)))
                snap = sdk._normalized(bundle, [])
                self.assertEqual(snap["production"]["franchises"], [args.franchise])
                self.assertEqual(sdk._normalized(json.loads(json.dumps(snap)), []), snap)
                self.assertEqual({e["id"] for e in snap["entries"]}, set(selected))
                for item in snap["entries"]:
                    original = selected[item["id"]]
                    self.assertEqual(item["scope"]["work"], args.work)
                    self.assertEqual(item["scope"]["edition"], args.edition)
                    self.assertEqual(item["source"]["sha256"], hashlib.sha256(data).hexdigest())
                    self.assertEqual(item["value"], original["text_en"])
                    self.assertEqual(item.get("revealed_in"), original.get("revealed_in"))


if __name__ == "__main__":
    unittest.main()
