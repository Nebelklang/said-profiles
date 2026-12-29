"""Manifest-only audit for Bible work IDs. This is not a title or lore index.

The input comes from a trusted snapshot. No path from it is opened.
Pass the original SHA256SUMS bytes to Catalogue and retain punctuation in IDs.
"""
import hashlib
import re
from collections import Counter, defaultdict

from bible_titles import _PATH, _HASH, resolve


class Catalogue:
    def __init__(self, data, *, expected_sha256=None):
        self.digest = hashlib.sha256(data).hexdigest()
        if expected_sha256 is not None and self.digest != expected_sha256:
            raise ValueError("Unexpected manifest revision")
        self.roots = set()
        self.by_id = defaultdict(dict)
        self.counts = Counter()
        seen = set()
        for row in data.decode("utf-8").splitlines():
            digest, sep, path = row.partition("  ")
            if not sep or not _HASH.fullmatch(digest) or not path or path != path.strip():
                raise ValueError("Malformed manifest row")
            if path in seen:
                raise ValueError("Duplicate manifest path")
            seen.add(path)
            if not path.startswith("bibles/"):
                continue
            parts = path.split("/")
            if any(k in {"", ".", ".."} for k in parts) or "\\" in path:
                raise ValueError("Invalid Bible path")
            if len(parts) == 3 and parts[2] == "franchise.json":
                self.roots.add(parts[1])
            if len(parts) < 3 or parts[2] != "works":
                continue
            match = _PATH.fullmatch(path)
            if not match:
                raise ValueError("Invalid work path")
            owner, key = match.groups()
            self.by_id[key][owner] = {"franchise": owner, "work": key, "path": path, "sha256": digest}
            self.counts[owner] += 1
        if not self.by_id or set(self.counts) - self.roots:
            raise ValueError("Absent work list or unmatched franchise root")

    def lookup(self, key, *, franchise=None):
        """One exact ID. Never strip separators, parse numerals or guess an owner."""
        if not isinstance(key, str) or not key or key != key.strip():
            raise ValueError("A work ID is required")
        if franchise is not None and (not isinstance(franchise, str) or not franchise.strip()):
            raise ValueError("Invalid franchise filter")
        items = self.by_id.get(key, {})
        hits = [dict(items[f]) for f in sorted(items) if franchise is None or f == franchise]
        status = "missing" if not hits else "unique" if len(hits) == 1 else "ambiguous"
        return dict(scope="manifest_paths_only", manifest_sha256=self.digest, status=status, matches=hits)

    def verify_hit(self, hit):
        """Check the selected title locator against this same manifest snapshot."""
        result = self.lookup(hit["work"], franchise=hit["franchise"])
        if result["status"] != "unique" or any(hit[k] != v for k, v in result["matches"][0].items()):
            raise ValueError("Index and manifest locators disagree")

    def audit_index(self, index, *, franchise=None):
        """Compare every intended work projection with manifest paths and digests.

        This measures locator coverage, not alias completeness. Unknown owners,
        an absent work projection or a stale digest must not narrow a tie.
        """
        if not isinstance(index, dict) or index.get("schema") != "said.profiles.index.v2":
            raise ValueError("Invalid catalogue schema")
        if not isinstance(index.get("profiles"), list):
            raise ValueError("Missing profiles")
        if franchise is not None and franchise not in self.roots:
            raise ValueError("Unknown franchise")
        expected = {item["path"]: item["sha256"] for items in self.by_id.values()
                    for owner, item in items.items() if franchise is None or owner == franchise}
        seen, stale, absent, foreign = set(), set(), set(), set()
        for row in index["profiles"]:
            if not isinstance(row, dict):
                raise ValueError("Invalid profile")
            path = row.get("path", "")
            if not isinstance(path, str):
                raise ValueError("Invalid path")
            m = _PATH.fullmatch(path)
            if not m:
                if row.get("kind") == "bible" and "work" in row:
                    raise ValueError("Work outside work path")
                continue
            if franchise is not None and franchise != m[1]:
                continue
            if path in seen:
                raise ValueError("Duplicate work path")
            seen.add(path)
            if path not in expected:
                foreign.add(path)
                continue
            if row.get("sha256") != expected[path]:
                stale.add(path)
            if row.get("kind") != "bible" or not isinstance(row.get("work"), dict):
                absent.add(path)
        absent.update(expected.keys() - seen)
        return {"expected": len(expected), "missing": sorted(absent),
                "stale": sorted(stale), "unexpected": sorted(foreign)}

    def checked_title(self, index, title, **filters):
        """Use resolve only after checking coverage for the requested franchise."""
        audit = self.audit_index(index, franchise=filters.get("franchise"))
        gaps = {k: len(audit[k]) for k in ("missing", "stale", "unexpected") if audit[k]}
        if gaps:
            return dict(scope="manifest_paths_only", status="review", matches=[], gaps=gaps)
        result = resolve(index, title, **filters)
        for hit in result["matches"]:
            self.verify_hit(hit)
        return result

    def conflicts(self):
        """Diagnostic groups only. A compacted key must never be used for selection."""
        compact = defaultdict(list)
        for key in sorted(self.by_id):
            compact[re.sub("[-_]+", "", key).casefold()].append(key)
        return {"multiple_owners": {k: sorted(v) for k, v in sorted(self.by_id.items()) if len(v) > 1},
                "lossy_keys": {k: v for k, v in compact.items() if len(v) > 1}}

    def compare_counts(self, expected):
        """Accept pairs instead of a dict so duplicates are observable."""
        ledger = {}
        for owner, count in expected:
            if owner in ledger or not owner or type(count) is not int or count < 0:
                raise ValueError("Invalid count row")
            ledger[owner] = count
        return {k: {"expected": ledger.get(k), "manifest": self.counts[k] if k in self.roots else None}
                for k in sorted(self.roots | set(ledger))
                if k not in self.roots or self.counts[k] != ledger.get(k)}
