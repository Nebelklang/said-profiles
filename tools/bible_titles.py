"""Resolve Bible work titles against a supplied said.profiles.index.v2.

Use the work record emitted by repository.work_search_record. The resolver
never opens paths from the index. Uniqueness is local to the supplied data.
"""

import argparse
import json
import re
import sys
import unicodedata


_VARIANTS = str.maketrans({"’": "'", "‘": "'", "‐": "-", "‑": "-"})
_PATH = re.compile(r"bibles/([a-z0-9][a-z0-9-]*)/works/([a-zA-Z0-9][a-zA-Z0-9_-]*)\.json")
_HASH = re.compile(r"[a-f0-9]{64}")


def _key(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Expected a non-empty title")
    # Keep accents, punctuation, numeric suffixes and Roman numerals significant.
    return " ".join(unicodedata.normalize("NFC", text).translate(_VARIANTS).casefold().split())


def _strings(value, field):
    if not isinstance(value, list) or not all(isinstance(s, str) and s.strip() for s in value):
        raise ValueError("Invalid " + field)
    return value


def resolve(index, title, *, franchise=None, medium=None, year=None,
            continuity=None, edition=None, edition_title=None):
    """Match exact normalized names. Filters are conjunctive and never relaxed.

    year means work year. Use an edition ID to distinguish releases. No edition
    is inferred from a work title, even if an edition happens to share it.
    """
    if (not isinstance(index, dict) or index.get("schema") != "said.profiles.index.v2"
            or not isinstance(index.get("profiles"), list)):
        raise ValueError("Expected a Profiles v2 index")
    if year is not None and type(year) is not int:
        raise ValueError("Expected integer work year")
    for value in (franchise, medium, continuity, edition):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError("Invalid filter")
    query = _key(title)
    label = _key(edition_title) if edition_title is not None else None
    seen_paths, seen_ids, matches = set(), set(), []
    for row in index["profiles"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid profile")
        if row.get("kind") != "bible" or "work" not in row:
            continue
        path, identity, digest = (row.get(k) for k in ("path", "id", "sha256"))
        match = _PATH.fullmatch(path) if isinstance(path, str) else None
        if not match or not isinstance(identity, str) or not isinstance(digest, str) or not _HASH.fullmatch(digest):
            raise ValueError("Missing or invalid Bible locator")
        owner, work_id = match.groups()
        if not re.fullmatch(r"bible:" + re.escape(owner) + r":[A-Za-z0-9][A-Za-z0-9_:-]*", identity):
            raise ValueError("Invalid franchise binding")
        if path in seen_paths or identity in seen_ids:
            raise ValueError("Duplicate work locator")
        seen_paths.add(path)
        seen_ids.add(identity)

        work = row["work"]
        if not isinstance(work, dict) or not isinstance(work.get("medium"), str) or not work["medium"].strip():
            raise ValueError("Invalid work")
        if "year" in work and type(work["year"]) is not int:
            raise ValueError("Invalid work year")
        aliases = _strings(work.get("aliases", []), "aliases")
        memberships = _strings(work.get("continuities", []), "continuities")
        names = [("title", work.get("title"))] + [("alias", alias) for alias in aliases]
        hits = [(kind, text) for kind, text in names if _key(text) == query]
        if (not hits or franchise is not None and franchise != owner
                or medium is not None and medium != work["medium"]
                or year is not None and year != work.get("year")
                or continuity is not None and continuity not in memberships):
            continue

        candidates = [(None, None)]
        if edition is not None or label is not None:
            editions = work.get("editions", {})
            if not isinstance(editions, dict):
                raise ValueError("Invalid edition table")
            candidates = []
            for key, name in editions.items():
                if not isinstance(key, str) or not key.strip():
                    raise ValueError("Invalid edition ID")
                normalized = _key(name)
                if (edition is None or edition == key) and (label is None or label == normalized):
                    candidates.append((key, name))

        for key, name in candidates:
            matches.append(dict(franchise=owner, work=work_id, profile=identity,
                                path=path, sha256=digest, medium=work["medium"],
                                year=work.get("year"), title=work["title"],
                                continuities=sorted(set(memberships)),
                                matched=[list(pair) for pair in sorted(set(hits))],
                                edition=key, edition_title=name))
    matches.sort(key=lambda hit: (hit["path"], hit["edition"] or ""))
    status = "missing" if not matches else "unique" if len(matches) == 1 else "ambiguous"
    return {"scope": "supplied_index", "status": status, "matches": matches}


def main():
    parser = argparse.ArgumentParser(description="Read an existing Profiles v2 index as UTF-8 JSON on stdin.")
    parser.add_argument("title")
    parser.add_argument("--year", type=int, help="Work year, independent of edition year")
    for name in ("franchise", "medium", "continuity", "edition", "edition-title"):
        parser.add_argument("--" + name)
    args = parser.parse_args()
    try:
        result = resolve(json.loads(sys.stdin.buffer.read().decode("utf-8")), **vars(args))
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))
    return {"unique": 0, "missing": 1, "ambiguous": 3}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
