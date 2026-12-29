"""Narrow one existing Bible title hit using the corresponding work bytes.

This module reads no paths and never guesses a region from a URL, a display
label or a locale. A reference-only edition or missing evidence stays open.
"""
import hashlib
import json
import re

from bible_titles import _key, _PATH


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _list(values):
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError("Invalid scope list")
    return values


def _bind(hit, data):
    if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != hit.get("sha256"):
        raise ValueError("Work content changed")
    path = _PATH.fullmatch(hit["path"])
    if not path or path.groups() != (hit["franchise"], hit["work"]):
        raise ValueError("Invalid work identity")
    obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    layer, work = obj["layer"], obj["work"]
    owner, identifier = path.groups()
    if (obj.get("schema") != "said.bible.layer.v1" or layer.get("level") != "work"
            or hit["profile"] != "bible:" + owner + ":" + layer["id"]
            or identifier != work.get("id") or owner not in _list(work.get("franchises"))
            or hit["medium"] != work.get("medium") or hit["year"] != work.get("year")
            or hit["title"] != next((work[k] for k in ("title_en", "title")
                                     if isinstance(work.get(k), str) and work[k].strip()), None)
            or hit["continuities"] != sorted(set(_list(work.get("continuities", []))))):
        raise ValueError("Index and work disagree")
    # Validate labels against their own fields. A correct work digest does
    # not attest to extra labels that a consumer may have placed in an index.
    aliases = [work.get(k) for k in ("title", "title_de", "title_ja", "title_ko",
                                     "title_zh", "title_original")]
    if isinstance(work.get("aliases"), list):
        aliases.extend(work["aliases"])
    supported = {("title", hit["title"])}
    supported.update(("alias", a) for a in aliases if isinstance(a, str)
                     and a.strip() and a != hit["title"])
    names = hit.get("matched")
    if (not isinstance(names, list) or not names
            or any(not isinstance(p, list) or len(p) != 2 or not all(isinstance(s, str) for s in p)
                   or tuple(p) not in supported for p in names)
            or len({_key(p[1]) for p in names}) != 1):
        raise ValueError("Unattested title or alias")
    if hit["edition"] is not None or hit["edition_title"] is not None:
        labels = []
        for e in work.get("editions", []):
            if isinstance(e, str):
                key = label = e.removeprefix("edition:")
            else:
                key, label = e["id"], e.get("title_en")
                if not isinstance(label, str) or not label.strip():
                    label = key
            if key == hit["edition"]:
                labels.append(label)
        if labels != [hit["edition_title"]]:
            raise ValueError("Unattested edition")
    scope = layer.get("scope_defaults", {})
    fields = dict(franchise=owner, work=identifier, works=identifier, media=hit["medium"],
                  edition=hit["edition"], editions=hit["edition"])
    if not isinstance(scope, dict):
        raise ValueError("Invalid work scope")
    for key, value in scope.items():
        values = _list(value if isinstance(value, list) else [value])
        if key in ("continuities", "lines"):
            if not values or not set(values) <= set(_list(work.get(key, []))):
                raise ValueError("Conflicting scope")
        elif key not in fields or fields[key] not in values:
            raise ValueError("Unknown or conflicting work scope")
    return obj


def _url(row):
    source = row.get("source") or {}
    url = source.get("url")
    if (row.get("evidence") == "source_backed" and row.get("status", "confirmed") == "confirmed"
            and isinstance(url, str) and url.startswith("https://")):
        return url
    return None


def _result(found, pending):
    status = ("ambiguous" if len(found) > 1 else "review" if pending
              else "unique" if found else "missing")
    return {"status": status, "matches": sorted(found, key=lambda x: x["id"]),
            "review": sorted(set(pending))}


def character(hit, data, name):
    """Match only explicit English names in this work. Never load a pronoun."""
    obj = _bind(hit, data)
    key = _key(name)
    found, pending = {}, []
    for row in obj["entries"]:
        subject = row.get("subject", {})
        if subject.get("type") != "character":
            continue
        identity = subject["id"]
        pairs = [(subject.get("label_en"), row)]
        pairs.extend((v["name"], v) for v in row.get("name_variants", [])
                     if v.get("language") == "en" and v.get("kind") in
                     {"performance_name", "credited_nickname", "documented_short_name"})
        for value, variant in pairs:
            if not value or _key(value) != key:
                continue
            scope = row.get("scope", {})
            # A release boundary or even one unresolved restriction is enough
            # to keep a name out of the automatic result.
            allowed = (not scope or scope == {"works": [hit["work"]]})
            if (not allowed or any(row.get(k) for k in
                    ("revealed_in", "preserve_ambiguity", "spoiler_policy"))
                    or not _url(row) or not _url(variant)
                    or (variant is not row and any(k in variant for k in
                        ("scope", "revealed_in", "preserve_ambiguity", "spoiler_policy")))
                    or row.get("status") != "confirmed" or not identity.startswith("character:")):
                pending.append(identity)
                continue
            item = dict(id=identity, name=subject["label_en"], matched=value, source=_url(variant))
            if row.get("review_needed"):
                item["review_needed"] = _list(row["review_needed"])
            note = row.get("label_review")
            if note:
                marker = note.get("marker")
                if (not isinstance(marker, str) or not marker.strip()
                        or not subject["label_en"].startswith(marker)
                        or note.get("evidence") != "inference"
                        or not isinstance(note.get("note_en"), str) or not note["note_en"].strip()):
                    raise ValueError("Invalid credit label note")
                item["label_review"] = {k: note[k] for k in ("marker", "note_en", "evidence")}
            found[identity] = item
    return _result(list(found.values()), pending)


def collective(hit, data, name):
    """Return membership as a reference only. A mention does not select an audience."""
    doc = _bind(hit, data)
    query = _key(name)
    people, pending, found, seen = set(), [], [], set()
    for row in doc["entries"]:
        subject = row.get("subject", {})
        if (subject.get("type") == "character" and row.get("status") == "confirmed"
                and row.get("scope") == {"works": [hit["work"]]} and _url(row)
                and not any(row.get(k) for k in ("revealed_in", "preserve_ambiguity", "spoiler_policy"))):
            people.add(subject["id"])
    for row in doc["entries"]:
        group = row.get("collective")
        if not group or _key(group["label_en"]) != query:
            continue
        identity = group["id"]
        if not identity.startswith("group:") or identity in seen:
            raise ValueError("Unbound or duplicate collective")
        seen.add(identity)
        members = _list(row.get("participants"))
        if (row.get("kind") != "world_fact" or row.get("status") != "confirmed"
                or row.get("subject", {}).get("type") != "relationship" or not _url(row)
                or row.get("scope") != {"works": [hit["work"]]}
                or any(row.get(k) for k in ("revealed_in", "preserve_ambiguity", "spoiler_policy"))
                or group.get("membership") != "participants"
                or set(group) != {"id", "label_en", "membership"}
                or len(members) < 2 or len(set(members)) != len(members)
                or not set(members) <= people):
            pending.append(identity)
            continue
        found.append(dict(id=identity, name=group["label_en"], members=sorted(members),
                          source=_url(row), address_status="review"))
    return _result(found, pending)


def editions(hit, data, *, platform=None, region=None, release_year=None, line=None):
    """Filter release evidence in the work. Match the region and year on one row."""
    obj = _bind(hit, data)
    for value in (platform, region, line):
        if value is not None:
            _key(value)
    if release_year is not None and type(release_year) is not int:
        raise ValueError("Expected integer release year")
    if line is not None and line not in _list(obj["work"].get("lines", [])):
        return _result([], [])
    found, pending, seen = [], [], set()
    for entry in obj["work"].get("editions", []):
        ref = isinstance(entry, str)
        ed = {"id": entry.removeprefix("edition:")} if ref else entry
        identity = ed["id"]
        if not isinstance(identity, str) or not identity.strip() or identity in seen:
            raise ValueError("Invalid or duplicate edition ID")
        seen.add(identity)
        if hit["edition"] is not None:
            if hit["edition"] != identity:
                continue
        if ref or not _url(ed):
            pending.append(identity)
            continue
        if platform is not None:
            platforms = _list(ed.get("platforms", []))
            if not platforms:
                pending.append(identity)
                continue
            if _key(platform) not in {_key(label) for label in platforms}:
                continue
        rows = [ed] + ed.get("regional_releases", [])
        eligible, unknown = [], False
        for row in rows:
            area = row.get("region") or row.get("release_region") or row.get("date_region")
            when = row.get("release_date")
            year = row.get("year")
            if when and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", when):
                if year is not None and year != int(when[:4]):
                    raise ValueError("Conflicting edition year")
                year = int(when[:4])
            if region is not None and area and _key(region) != _key(area):
                continue
            if release_year is not None and type(year) is int and release_year != year:
                continue
            if ((region is not None and not area) or not _url(row)
                    or (release_year is not None and type(year) is not int)):
                unknown = True
                continue
            eligible.append(dict(region=area, year=year, date=when, source=_url(row)))
        if eligible:
            found.append(dict(id=identity, releases=eligible))
        elif unknown:
            pending.append(identity)
    if hit["edition"] is not None and hit["edition"] not in seen:
        raise ValueError("Edition not present in work")
    return _result(found, pending)
