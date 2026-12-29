"""Verify direct parent boundaries and reciprocal package links in Profiles.

Results are for editorial review. A package relationship does not import
a story fact, an address, a voice track or a regional release date.
"""
from bible_scope import _bind, _list, _url, _unique
import hashlib
import json


def parent_audit(hit, data, parents):
    """parents maps full catalogue IDs to (profile record, bytes).
    Direct continuity and line layers only. Report absent higher layers.
    """
    child = _bind(hit, data)
    work, owner = child["work"], hit["franchise"]
    ident = "bible:" + owner + ":"
    declared = _list(child["layer"].get("parents", []))
    if len(set(declared)) != len(declared):
        raise ValueError("Duplicate parent")
    report = {"missing": [], "explicit": [], "excluded": [], "review": [], "upstream": []}
    for ref in declared:
        key = ident + ref
        if key not in parents:
            report["missing"].append(key)
            continue
        record, raw = parents[key]
        if (record.get("kind") != "bible" or record.get("id") != key
                or hashlib.sha256(raw).hexdigest() != record.get("sha256")):
            raise ValueError("Parent record mismatch")
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        layer = obj["layer"]
        if obj["schema"] != "said.bible.layer.v1" or layer.get("id") != ref:
            raise ValueError("Wrong layer")
        upstream = _list(layer.get("parents", []))
        if ref in upstream or child["layer"]["id"] in upstream:
            raise ValueError("Cyclic direct parent")
        report["upstream"].extend(ident + p for p in upstream)
        level = layer["level"]
        if level not in {"continuity", "line"}:
            report["review"].append(key)
            continue
        field = "continuities" if level == "continuity" else "lines"
        member = obj[level]["id"]
        path = "bibles/" + owner + "/" + field + "/" + member + ".json"
        if (record["path"] != path or "/" in member or "\\" in member or member in {".", ".."}
                or member not in _list(work.get(field, []))):
            raise ValueError("Parent membership mismatch")
        defaults = layer.get("scope_defaults", {})
        dimensions = {"works": [work["id"]], "continuities": work["continuities"],
                      "lines": work["lines"]}
        if (defaults.get("franchise", owner) != owner or
                member not in _list(defaults.get(field, [member]))):
            raise ValueError("Parent defaults conflict")
        unique_rows = set()
        for row in obj["entries"]:
            if row["id"] in unique_rows:
                raise ValueError("Duplicate parent fact")
            unique_rows.add(row["id"])
            scope = row.get("scope", {})
            label = key + "/" + row["id"]
            scopes = (defaults, scope)
            if any(s.get("franchise", owner) != owner or any(
                    f in s and not set(_list(s[f])).intersection(values)
                    for f, values in dimensions.items()) for s in scopes):
                report["excluded"].append(label)
                continue
            if (any(set(s) - {"franchise", *dimensions} for s in scopes)
                    or len(work["continuities"]) != 1 or len(work["franchises"]) != 1
                    or (level == "line" and len(work["lines"]) != 1)
                    or "works" not in scope or row.get("domain") == "catalogue_metadata"
                    or row.get("kind") != "world_fact"
                    or any(row.get(k) for k in ("revealed_in", "spoiler_policy", "preserve_ambiguity"))
                    or not all(item.get("status") == "confirmed" and _url(item)
                               for item in (layer, obj[level], row))):
                report["review"].append(label)
                continue
            report["explicit"].append(label)
    return {k: sorted(set(v)) for k, v in report.items()}


def included_editions(main_hit, main_data, extra_hit, extra_data):
    """Match two named works and their bidirectional edition declarations."""
    main = _bind(main_hit, main_data)["work"]
    extra = _bind(extra_hit, extra_data)["work"]
    if (main_hit["franchise"] != extra_hit["franchise"] or main["id"] == extra["id"]
            or main["medium"] != extra["medium"]
            or not set(_list(main["continuities"])).intersection(_list(extra["continuities"]))):
        raise ValueError("Unrelated package scopes")

    def index(work):
        result = {}
        for ed in work["editions"]:
            if not isinstance(ed, dict) or not ed.get("id"):
                raise ValueError("Inline editions required")
            if ed["id"] in result:
                raise ValueError("Duplicate package ID")
            result[ed["id"]] = ed
        return result

    main_rows, extra_rows = index(main), index(extra)
    hosts = {k for k, e in main_rows.items() if extra["id"] in _list(e.get("includes_works", []))}
    linked, review, seen = [], set(), set()
    for eid, row in extra_rows.items():
        host = row.get("included_in_edition")
        if host is None:
            continue
        if host not in hosts:
            review.add(eid)
            continue
        seen.add(host)
        container = main_rows[host]
        platforms = set(_list(container.get("platforms", []))) & set(_list(row.get("platforms", [])))
        if not platforms or not _url(container) or not _url(row):
            review.add(eid)
            continue
        if (main_hit["edition"] not in (None, host) or extra_hit["edition"] not in (None, eid)):
            continue
        linked.append(dict(container=host, included=eid, platforms=sorted(platforms),
                           sources=sorted({_url(container), _url(row)})))
    review.update(hosts - seen)
    return {"links": sorted(linked, key=lambda x: (x["container"], x["included"])),
            "review": sorted(review)}
