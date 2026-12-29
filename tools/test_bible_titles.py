"""Offline title tests. Six source projections plus explicit synthetic collisions."""

from copy import deepcopy
import sys
import unittest

if __name__ == "__main__" and "bible_titles" not in sys.modules:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from bible_titles import resolve


# Search-field projections of the work files at 7b25cae6. Each path and
# checksum identifies its exact source. No full index is required here.
PROJECTED = [{'id': 'bible:god-of-war:work-gow-2018',
  'kind': 'bible',
  'path': 'bibles/god-of-war/works/gow-2018.json',
  'sha256': '3752aa04e6f908b41206febef75621a8b48fd7aab18dcd2a1a506d72bc814e78',
  'work': {'title': 'God of War', 'medium': 'game', 'year': 2018, 'continuities': ['norse-saga']}},
 {'id': 'bible:god-of-war:work-gow-ragnarok-2022',
  'kind': 'bible',
  'path': 'bibles/god-of-war/works/gow-ragnarok-2022.json',
  'sha256': 'f29a40047f4fa9af4d16f818e184368559eebfc4b523e4557461d18f73b70a6e',
  'work': {'title': 'God of War Ragnarök',
           'medium': 'game',
           'year': 2022,
           'continuities': ['norse-saga']}},
 {'id': 'bible:the-last-of-us:tlou-game',
  'kind': 'bible',
  'path': 'bibles/the-last-of-us/works/tlou-game.json',
  'sha256': '8194be516441a3743758d488cbe061183f16ae60815c0c39c0048c81cf8d053b',
  'work': {'title': 'The Last of Us',
           'medium': 'game',
           'year': 2013,
           'continuities': ['game-canon'],
           'editions': {'edition-tlou-game-ps3-2013': 'The Last of Us',
                        'edition-tlou-remastered-ps4-2014': 'The Last of Us Remastered',
                        'edition-tlou-part-i-ps5-2022': 'The Last of Us Part I',
                        'edition-tlou-part-i-pc-2023': 'The Last of Us Part I'}}},
 {'id': 'bible:marvel-cinematic-and-games:work-sm-2',
  'kind': 'bible',
  'path': 'bibles/marvel-cinematic-and-games/works/sm-2.json',
  'sha256': '306f94d6b229446092def7447d795cfa4e037d7e734041da3a148dd7f37d5bdf',
  'work': {'title': 'Marvel’s Spider-Man 2',
           'medium': 'game',
           'year': 2023,
           'continuities': ['insomniac'],
           'editions': {'edition-sm-2-ps5-standard': 'Standard Edition',
                        'edition-sm-2-ps5-digital-deluxe': 'Digital Deluxe Edition',
                        'edition-sm-2-ps5-collector': 'Collector’s Edition',
                        'edition-sm-2-pc-standard': 'Standard Edition',
                        'edition-sm-2-pc-digital-deluxe': 'Digital Deluxe Edition'}}},
 {'id': 'bible:final-fantasy:work:ff-vii-remake',
  'kind': 'bible',
  'path': 'bibles/final-fantasy/works/ff-vii-remake.json',
  'sha256': 'bddafdd0f46004bee6ffe3eb7295ebc6f2b9130e7d07fb7f08f7c7355bb60f64',
  'work': {'title': 'Final Fantasy VII Remake',
           'medium': 'game',
           'year': 2020,
           'continuities': ['continuity:ff-vii-remake-project'],
           'editions': {'edition:ff-vii-remake:intergrade-2021': 'Intergrade',
                        'edition:ff-vii-remake:intergrade-pc': 'Intergrade PC version',
                        'edition:ff-vii-remake:intergrade-2026': 'Intergrade — Switch 2 and Xbox '
                                                                 'release'}}},
 {'id': 'bible:grand-theft-auto:work-grand-theft-auto-6',
  'kind': 'bible',
  'path': 'bibles/grand-theft-auto/works/grand-theft-auto-6.json',
  'sha256': '99d3694389f9088b515e09f261a1f4079d1c1ff16f073d97425c9f7c53cc4aeb',
  'work': {'title': 'Grand Theft Auto VI',
           'medium': 'game',
           'year': 2026,
           'continuities': ['hd-universe']}}]


def catalogue(*rows):
    return {"schema": "said.profiles.index.v2", "profiles": list(rows)}


def synthetic(owner, key, title, *, aliases=(), medium="game", year=1990, continuity="first"):
    return {"kind": "bible", "path": f"bibles/{owner}/works/{key}.json",
            "id": f"bible:{owner}:layer-{key}", "sha256": "0" * 64,
            "work": {"title": title, "aliases": list(aliases), "year": year,
                     "continuities": [continuity], "medium": medium}}


class TitleTests(unittest.TestCase):
    def setUp(self):
        self.data = catalogue(*deepcopy(PROJECTED))

    def test_pinned_work_locators(self):
        before = deepcopy(self.data)
        for row in PROJECTED:
            result = resolve(self.data, row["work"]["title"])
            with self.subTest(path=row["path"]):
                self.assertEqual(result["status"], "unique")
                hit, = result["matches"]
                self.assertEqual(hit["profile"], row["id"])
                self.assertEqual(hit["path"], row["path"])
                self.assertEqual(hit["sha256"], row["sha256"])
                self.assertIsNone(hit["edition"])
                self.assertEqual(hit["work"], row["path"].split("/")[-1][:-5])
        self.assertEqual(before, self.data)

    def test_edition_name_collision(self):
        result = resolve(self.data, "The Last of Us", edition_title="The Last of Us Part I")
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual({row["edition"] for row in result["matches"]},
                         {"edition-tlou-part-i-ps5-2022", "edition-tlou-part-i-pc-2023"})
        self.assertEqual({row["year"] for row in result["matches"]}, {2013})
        self.assertEqual(resolve(self.data, "The Last of Us", year=2022)["status"], "missing")
        unique = resolve(self.data, "The Last of Us", edition_title="The Last of Us Part I",
                         edition="edition-tlou-part-i-pc-2023")
        self.assertEqual(unique["status"], "unique")
        self.assertEqual(resolve(self.data, "The Last of Us Part I")["status"], "missing")
        self.assertEqual(resolve(self.data, "The Last of Us", edition_title="The Last of Us Part I",
                                 edition="edition-tlou-game-ps3-2013")["status"], "missing")

    def test_multiple_generic_edition_labels(self):
        for label in ("Standard Edition", "Digital Deluxe Edition"):
            x = resolve(self.data, "Marvel's Spider-Man 2", edition_title=label)
            self.assertEqual((x["status"], len(x["matches"])), ("ambiguous", 2))
            self.assertEqual(resolve(self.data, label)["status"], "missing")

    def test_unicode_does_not_invent_translations(self):
        self.assertEqual(resolve(self.data, "  MARVEL'S  Spider‑Man  2 ")["status"], "unique")
        self.assertEqual(resolve(self.data, "God of War Ragnaro\u0308k")["status"], "unique")
        for missing in ("God of War Ragnarok", "GTA 6", "Grand Theft Auto 6", "Grand Theft Auto",
                        "Final Fantasy VII", "Spider-Man 2"):
            self.assertEqual(resolve(self.data, missing)["matches"], [])

    def test_edition_key_with_colon(self):
        result = resolve(self.data, "Final Fantasy VII Remake", edition="edition:ff-vii-remake:intergrade-pc")
        self.assertEqual(result["status"], "unique")
        self.assertEqual(result["matches"][0]["edition_title"], "Intergrade PC version")

    def test_same_title_different_year_or_medium(self):
        rows = [synthetic("one", "old", "Signal"),
                synthetic("one", "new", "Signal", year=2020, continuity="second"),
                synthetic("two", "old", "Signal", medium="film")]
        self.assertEqual(resolve(catalogue(*rows), "Signal"), resolve(catalogue(*reversed(rows)), "Signal"))
        self.assertEqual(len(resolve(catalogue(*rows), "Signal")["matches"]), 3)
        self.assertEqual(resolve(catalogue(*rows), "Signal", franchise="one")["status"], "ambiguous")
        self.assertEqual(resolve(catalogue(*rows), "Signal", medium="film")["status"], "unique")
        self.assertEqual(resolve(catalogue(*rows), "Signal", year=2020, continuity="first")["status"], "missing")
        self.assertEqual(resolve(catalogue(*rows), "Signal", year=1990, medium="game")["matches"][0]["work"], "old")

    def test_alias_collision_never_picks_first(self):
        a = synthetic("a", "source", "North", aliases=["South", "south", "South"])
        b = synthetic("b", "other", "South")
        c = synthetic("a", "third", "East", aliases=["South"])
        result = resolve(catalogue(a, b, c), "South")
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["matches"]), 3)
        self.assertEqual(resolve(catalogue(a), "south")["status"], "unique")
        self.assertEqual(resolve(catalogue(a, b, c), "South", franchise="b")["matches"][0]["matched"],
                         [["title", "South"]])
        self.assertEqual(resolve(catalogue(a, b, c), "South", franchise="a")["status"], "ambiguous")

    def test_foreign_or_invalid_input(self):
        x = synthetic("one", "old", "Signal")
        for row in (dict(x, path="../works/old.json"), dict(x, id="bible:other:old"),
                    dict(x, sha256="bad"), dict(x, work=dict(x["work"], aliases="Signal"))):
            with self.assertRaises(ValueError):
                resolve(catalogue(row), "Signal")
        with self.assertRaises(ValueError):
            resolve(catalogue(x, x), "Signal")
        with self.assertRaises(ValueError):
            resolve({}, "Signal")
        with self.assertRaises(ValueError):
            resolve(self.data, " ")
        with self.assertRaises(ValueError):
            resolve(self.data, "Signal", year=True)
        self.assertEqual(resolve(catalogue({"kind": "game"}, {"kind": "bible"}), "Signal")["status"], "missing")


if __name__ == "__main__":
    unittest.main()
