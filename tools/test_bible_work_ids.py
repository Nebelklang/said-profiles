"""Path tests for the supplied manifest. No work content is inferred from a path."""
from pathlib import Path
import sys
import unittest

if __name__ == "__main__" and "bible_work_ids" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from bible_work_ids import Catalogue


def manifest_bytes():
    return (Path(__file__).resolve().parents[1] / "SHA256SUMS").read_bytes()


class ManifestChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = manifest_bytes()
        cls.catalogue = Catalogue(cls.raw)

    def test_incomplete_index_cannot_make_a_title_unique(self):
        # Synthetic titles on real locators. No inferred catalogue labels.
        data = {"schema": "said.profiles.index.v2", "profiles": []}
        owner = "grand-theft-auto"
        for key in self.catalogue.by_id:
            for loc in self.catalogue.lookup(key, franchise=owner)["matches"]:
                data["profiles"].append(dict(
                    path=loc["path"], sha256=loc["sha256"], kind="bible",
                    id="bible:" + owner + ":" + key,
                    work={"title": "Shared" if len(data["profiles"]) < 2 else key, "medium": "game"}))
        search = self.catalogue.checked_title
        self.assertEqual(search(data, "Shared")["status"], "review")
        self.assertEqual(search(data, "Shared", franchise=owner)["status"], "ambiguous")
        dropped = data["profiles"].pop(0)
        incomplete = search(data, "Shared", franchise=owner)
        self.assertEqual(incomplete["gaps"], {"missing": 1})
        self.assertEqual(incomplete["matches"], [])
        data["profiles"].append(dropped)
        dropped["sha256"] = "0" * 64
        self.assertEqual(search(data, "Shared", franchise=owner)["gaps"], {"stale": 1})
        dropped.pop("work")
        self.assertEqual(search(data, "Shared", franchise=owner)["gaps"], {"missing": 1, "stale": 1})

    def test_extra_or_duplicate_index_row(self):
        fake = {"kind": "bible", "path": "bibles/synthetic/works/example.json", "work": {}}
        data = {"schema": "said.profiles.index.v2", "profiles": [fake]}
        audit = self.catalogue.audit_index(data)
        self.assertEqual(audit["unexpected"], [fake["path"]])
        data["profiles"].append(fake)
        with self.assertRaises(ValueError):
            self.catalogue.audit_index(data)
        with self.assertRaises(ValueError):
            self.catalogue.audit_index(data, franchise="no-such-franchise")

    def test_exact_key_collisions(self):
        for key, owners in self.catalogue.conflicts()["multiple_owners"].items():
            result = self.catalogue.lookup(key)
            self.assertEqual(result["status"], "ambiguous")
            self.assertEqual([r["franchise"] for r in result["matches"]], owners)
            for record in result["matches"]:
                one = self.catalogue.lookup(key, franchise=record["franchise"])
                self.assertEqual(one["matches"], [record])
                self.catalogue.verify_hit(record)
                self.assertNotIn("title", record)

    def test_multiple_franchises(self):
        for key, expected in {
                "heroes": {"fire-emblem", "asterix", "dragon-age"},
                "rebirth": {"final-fantasy-vii", "tales-of", "binding-of-isaac"},
                "tokyo-mirage": {"fire-emblem", "shin-megami-tensei"}}.items():
            self.assertTrue(expected <= set(self.catalogue.conflicts()["multiple_owners"][key]))
            self.assertEqual(self.catalogue.lookup(key, franchise="grand-theft-auto")["status"], "missing")

    def test_separators_are_semantic(self):
        compact = self.catalogue.conflicts()["lossy_keys"]
        for key, variants in {
                "dqiiihd": {"dq-i-ii-hd", "dq-iii-hd"},
                "shenmueiii": {"shenmue-i-ii", "shenmue-iii"}}.items():
            self.assertTrue(variants <= set(compact[key]))
            self.assertEqual(self.catalogue.lookup(key)["status"], "missing")
            for name in variants:
                hits = self.catalogue.lookup(name)["matches"]
                self.assertGreater(len(hits), 0)
                self.assertEqual({h["work"] for h in hits}, {name})

    def test_no_cache_corruption(self):
        record = self.catalogue.lookup("heroes")["matches"][0]
        record["sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            self.catalogue.verify_hit(record)
        other = self.catalogue.lookup("heroes")["matches"][0]
        self.assertNotEqual(other["sha256"], record["sha256"])
        with self.assertRaises(ValueError):
            self.catalogue.verify_hit(dict(other, franchise="grand-theft-auto"))

    def test_stale_manifest_and_duplicate_path(self):
        with self.assertRaises(ValueError):
            Catalogue(self.raw, expected_sha256="0" * 64)
        with self.assertRaises(ValueError):
            Catalogue(self.raw.splitlines()[0] + b"\n" + self.raw)

    def test_independent_count_failures(self):
        expected = [(k, self.catalogue.counts[k]) for k in sorted(self.catalogue.roots)]
        self.assertEqual(self.catalogue.compare_counts(expected), {})
        owner, count = expected[0]
        self.assertEqual(self.catalogue.compare_counts(expected[1:]),
                         {owner: {"expected": None, "manifest": count}})
        mismatch = self.catalogue.compare_counts([(owner, count + 1)] + expected[1:])
        self.assertEqual(mismatch, {owner: {"expected": count + 1, "manifest": count}})
        with self.assertRaises(ValueError):
            self.catalogue.compare_counts(expected + [(owner, count)])

    def test_reject_partial_or_malformed_rows(self):
        first = self.catalogue.lookup("heroes")["matches"][0]
        row = first["sha256"] + "  " + first["path"]
        for data in [row, row.replace("/works/", "/works/../"), row.replace("  ", " ")]:
            with self.assertRaises(ValueError):
                Catalogue(data.encode())


if __name__ == "__main__":
    unittest.main()
