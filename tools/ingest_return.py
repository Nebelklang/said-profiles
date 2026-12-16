"""Import data profiles from a completed, checksummed research return."""

import argparse
from collections import Counter
from pathlib import Path, PurePosixPath
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repository import (
    BIBLE, GAME, GENERATED, KINDS, MEDIA, MIDDLEWARE, REGISTER, ROOT, Invalid, blob, compact_games, digest, file_snapshot, game_path,
    json_object, load_allow, load_patterns, manifests, require, strings, validate_game, verify, write_changes,
    RESEARCH_SCHEMAS, validate_research,
    writer_lock,
    validate_layer, validate_media, validate_register,
)
from compaction import game_data
from return_data import (
    bible_path, compact_bible, compact_media, compact_register, compact_research, compact_tool_catalog,
    research_location, source_ids,
)


ALIASES = {"rage": "rockstar-rage", "creation-engine": "creation",
           "capcom-re-engine": "re-engine", "valve-source": "source", "source-1": "source"}
DOCUMENTS_RELATIVE_PATHS = {
    "Planescape Torment - Enhanced Edition",
    "Planescape Torment - Enhanced Edition/override/dialog.tlk",
}


def canonical_parent(item):
    if item.startswith("engine:"):
        return "engine:" + ALIASES.get(item[7:], item[7:])
    return item


def read_return(root):
    status = root.parent / "status.txt"
    if not status.is_file():
        status = root / "status.txt"
    if status.is_file():
        lines = status.read_text(encoding="utf-8-sig").splitlines()
        require(lines and re.fullmatch(r"exit 0(?: .*)?", lines[-1].strip()), "return is not complete")
    files = file_snapshot(root)
    if root.name == "rueckgabe" and (root.parent / "meta.json").is_file():
        require(json_object((root.parent / "meta.json").read_bytes()).get("status") == "abgeholt",
                "return has not been collected")
    names = [name for name in ("SHA256SUMS.txt", "SHA256SUMS") if name in files]
    require(len(names) == 1, "return needs one SHA-256 manifest")
    manifest = names[0]
    listed = set()
    for line in files[manifest].decode("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        require(match, "invalid return checksum line")
        sha, path = match.groups()
        require(path in files and path not in listed and path != manifest,
                "unknown or duplicate path in return checksums")
        require(digest(files[path]) == sha.lower(), f"return checksum mismatch: {path}")
        listed.add(path)
    receipt = {"_PRUEFBERICHT.json"} if root.name == "rueckgabe" else set()
    require(set(files) - {manifest, "status.txt"} - receipt == listed - {"status.txt"} - receipt,
            "return checksum inventory is incomplete")
    return files


def profile_location(path):
    parts = PurePosixPath(path).parts
    subtree = parts[1:] if parts[0] == "dateien" else parts
    if subtree and subtree[0] == "title-profiles" and len(subtree) == 2 and subtree[-1].endswith(".json"):
        return "title"
    if subtree and subtree[0] in ("game-profiles", "games"):
        subtree = subtree[1:]
    if (len(subtree) in (2, 3) and subtree[0] in KINDS.values() and subtree[-1].endswith(".json")
            and (len(subtree) == 2 or (subtree[0] == "titles" and subtree[-1] == "profile.json"))):
        return next(kind for kind, plural in KINDS.items() if plural == subtree[0])
    return None


def normalize(obj, kind):
    require(obj.get("schema") == GAME, "unknown return profile schema")
    for field in ("kind", "profile_kind", "profile_type"):
        declared = obj.get(field)
        if isinstance(declared, str) and declared in KINDS:
            require(declared == kind, "profile kind conflicts with its return directory")
    obj["kind"] = kind
    if obj.get("release_status") == "unverified_research":
        obj.setdefault("profile_status", "unverified")
    obj.setdefault("profile_version", "0.1.0")
    obj.pop("profile_kind", None)
    obj.pop("profile_type", None)
    engine = obj.get("engine") or {}
    require(isinstance(engine, dict), "invalid engine reference")
    if kind == "engine":
        name = obj.get("profile_id")
        require(isinstance(name, str), "missing engine profile ID")
        obj["profile_id"] = ALIASES.get(name, name)
        if engine:
            engine["family"] = obj["profile_id"]
    parents = obj.get("inherits")
    if parents is None:
        parents = []
        if kind == "title" and isinstance(engine.get("family"), str):
            family = engine["family"]
            if family == "valve-source" and engine.get("runtime") == "source-2":
                family = "source-2"
            parents.append("engine:" + ALIASES.get(family, family))
    require(isinstance(parents, list) and all(isinstance(item, str) for item in parents),
            "invalid inheritance references")
    obj["inherits"] = [canonical_parent(item) for item in parents]
    if obj.get("editions") is None:
        obj.pop("editions", None)
    editions = obj.get("editions", [])
    require(isinstance(editions, list), "invalid editions")
    for edition in editions:
        require(isinstance(edition, dict), "invalid edition")
        if "differences" not in edition:
            identity = {"id", "inherits", "inheritance_mode", "evidence", "confidence", "sources"}
            differences = {key: edition.pop(key) for key in list(edition) if key not in identity}
            edition["differences"] = differences
        if isinstance(edition.get("differences"), str):
            edition["differences"] = {"note": edition["differences"]}
        if "inherits" in edition:
            branch = edition["inherits"]
            require(isinstance(branch, list) and all(isinstance(item, str) for item in branch),
                    "invalid edition inheritance")
            edition["inherits"] = [canonical_parent(item) for item in branch]
    if kind == "title" and engine:
        for field in ("family", "profile_id", "engine_profile", "engine_profile_id"):
            engine.pop(field, None)
    if obj.get("profile_id") == "planescape-torment-pc":
        def known_folder(value):
            if isinstance(value, dict):
                return {key: known_folder(child) for key, child in value.items()}
            if isinstance(value, list):
                return [known_folder(child) for child in value]
            if isinstance(value, str):
                folder, _, relative = value.partition("/")
                if folder == "Documents" and relative in DOCUMENTS_RELATIVE_PATHS:
                    return "%DOCUMENTS%/" + relative
            return value

        obj = known_folder(obj)
    return obj


def source_links(files):
    """Read public citations from the source register as plain text."""
    records = {}
    for path in ("QUELLEN.md", "SOURCES.md", "INDEX.md"):
        heading = None
        for line in files.get(path, b"").decode("utf-8-sig").splitlines():
            if line.startswith("#"):
                match = re.fullmatch(r"### ([A-Za-z0-9_.-]+)", line)
                heading = match[1] if match else None
            for match in re.finditer(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", line):
                label, url = match.groups()
                inline = re.match(r"([\w.-]+) [·—] (.+)", label)
                if inline:
                    identifier, label = inline.groups()
                else:
                    preceding = re.findall(r"`([A-Za-z0-9_.-]+)`", line[:match.start()])
                    table = re.match(r"\|\s*([A-Za-z0-9_.-]+)\s*\|", line)
                    bold = re.match(r"- \*\*([A-Za-z0-9_.-]+)\*\*", line)
                    match_id = table or bold
                    identifier = preceding[-1] if preceding else match_id[1] if match_id else heading
                if identifier:
                    records.setdefault(identifier, {"id": identifier, "ref": label, "url": url})
    return records


def engine_research(files):
    """Resolve structured engine research and explicit parent declarations to public citations."""
    data = files.get("dateien/game-profiles/engine_findings.json")
    if not data:
        return {}, {}, []
    document = json_object(data)
    registry = {**{key: row["url"] for key, row in source_links(files).items()}, **dict(source_ids(document))}
    rejected = []
    parents, findings = {}, {}

    def citations(row):
        branches = [row.get("evidence"), row]
        refs = {ref for branch in branches if isinstance(branch, dict) for name in
                ("source", "sources", "refs", "corroborating_sources")
                for ref in strings(branch.get(name))}
        return sorted({registry.get(ref, ref) for ref in refs
                       if registry.get(ref, ref).startswith(("https://", "http://"))})

    for row in document.get("engine_findings", []):
        if not isinstance(row, dict):
            continue
        identifier = row.get("id")
        target = next((row[key] for key in ("target", "profile", "parent", "applies_to")
                       if isinstance(row.get(key), str) and ":" in row[key]), None)
        urls = citations(row)
        if not identifier or not target or not urls:
            rejected.append((str(identifier), "engine finding has no target or source"))
            continue
        finding = {key: value for key, value in row.items()
                   if key not in {"target", "profile", "parent", "evidence", "sources", "profile_refs",
                                  "claim_status", "confidence"}
                   and not (key == "applies_to" and value == target)}
        for field in ("fact", "finding"):
            if field in finding:
                finding["summary"] = finding.pop(field)
        finding["evidence"] = {"sources": urls}
        evidence = row.get("evidence")
        for key in ("confidence", "classification"):
            value = evidence.get(key) if isinstance(evidence, dict) else row.get(key)
            if value:
                finding["evidence"][key] = value
        findings.setdefault(canonical_parent(target), []).append(finding)
    for row in document.get("new_ids", []):
        if not isinstance(row, dict):
            continue
        identifier, name = row.get("id"), row.get("name", row.get("display_name"))
        if not isinstance(identifier, str) or not isinstance(name, str):
            continue
        if ":" not in identifier and row.get("kind") in KINDS:
            identifier = row["kind"] + ":" + identifier
        identifier = canonical_parent(identifier)
        urls = citations(row) or sorted({url for finding in findings.get(identifier, ())
                                        for url in finding["evidence"]["sources"]})
        kind, _, key = identifier.partition(":")
        if kind not in KINDS or kind == "title" or not urls:
            continue
        profile = {"schema": GAME, "kind": kind, "profile_id": key, "profile_version": "0.1.0",
                   kind: {"family": name}, "evidence": {"sources": [{"url": url} for url in urls]}}
        try:
            identifier, _, _, _ = validate_game(profile)
        except Invalid as error:
            rejected.append((identifier, str(error)))
        else:
            parents[identifier] = (game_path(kind, key), profile)
    return parents, findings, rejected


def collect_candidates(files, rejections=None):
    profiles = {}
    reductions = {}
    registry = source_links(files)
    metadata = json_object(files["METADATA.json"]) if "METADATA.json" in files else {}
    job = metadata.get("auftrag")
    variant = "dub" if isinstance(job, str) and re.search(r"(?i)(?:^|-)dub(?:-|$)", job) else "general"
    for path, data in sorted(files.items()):
        kind = profile_location(path)
        target = bible_path(path)
        parts = PurePosixPath(path).parts
        is_json = path.endswith(".json")
        research = research_location(parts) if is_json else None
        locale = is_json and "locales" in parts
        guidance = is_json and "media-formats" in parts and "guidance" in parts
        media = is_json and (guidance or "media" in parts or ("media-formats" in parts and "formats" in parts))
        tools = is_json and parts[:2] == ("dateien", "image-localization")
        flat = is_json and len(parts) == 2 and parts[0] == "dateien"
        if kind is None and target is None and not locale and not media and not tools and not flat and not research:
            if is_json and parts[0] == "dateien":
                try:
                    schema = json_object(data).get("schema")
                except Invalid:
                    schema = None
                if schema in (GAME, BIBLE, REGISTER, MEDIA, *RESEARCH_SCHEMAS.values()):
                    message = "profile is in an unsupported research return layout"
                    if rejections is None:
                        raise Invalid(f"{path}: {message}")
                    rejections.append((path, message))
            continue
        try:
            obj = json_object(data)
            drops = Counter()
            if target:
                obj, drops = compact_bible(obj)
                identifier, _, _, _ = validate_layer(obj, target.split("/")[1], set())
            elif research:
                obj, drops = compact_research(obj, research, parts, registry)
                identifier, target = validate_research(research, obj)
            elif locale:
                # The research package may include a non-normative listening fixture.
                if parts[-1] == "tts_validation_cases.json" and "schema" not in obj:
                    continue
                obj, drops = compact_register(obj, variant)
                identifier, target = validate_register(obj)
            elif media:
                obj, drops = compact_media(obj, guidance, registry)
                identifier, target = validate_media(obj)
            elif tools:
                obj, drops = compact_tool_catalog(obj)
                identifier, target = validate_media(obj)
            else:
                if flat and kind is None:
                    if obj.get("schema") != GAME:
                        continue
                    kind = obj.get("kind")
                    require(isinstance(kind, str) and kind in KINDS, "flat game profile requires a declared kind")
                obj = normalize(obj, kind)
                if kind == "engine" and obj.get("profile_id") in MIDDLEWARE:
                    obj["kind"] = "middleware"
                if isinstance(obj.get("source_registry"), str):
                    obj.pop("source_registry")
                mentioned = set(strings(obj))
                sources = [registry[key] for key in sorted(mentioned & registry.keys())]
                if sources and "source_references" not in obj:
                    obj["source_references"] = sources
                identifier, kind, _, _ = validate_game(obj)
                target = game_path(kind, obj["profile_id"])
            require(identifier not in profiles, f"duplicate inbound ID {identifier}")
        except Invalid as error:
            if rejections is None:
                raise Invalid(f"{path}: {error}") from None
            rejections.append((path, str(error)))
            continue
        profiles[identifier] = (target, obj)
        reductions[identifier] = drops
    if not profiles:
        layouts = sorted({"/".join(PurePosixPath(path).parts[:2])
                          for path in files if path.endswith(".json") and path != "METADATA.json"})
        raise Invalid("unsupported research return layout: " + (", ".join(layouts) or "no JSON payload"))
    return profiles, reductions


def candidates(files):
    return collect_candidates(files)[0]


def add_findings(profile, observations):
    """Append cited findings by ID and leave established findings intact."""
    known = {row["id"]: row for row in profile.get("findings", [])
             if isinstance(row, dict) and isinstance(row.get("id"), str)}
    differences = []
    additions = []
    for row in observations:
        clean, _ = game_data(row)
        key = clean.get("id")
        if not isinstance(key, str) or not clean.get("evidence", {}).get("sources"):
            continue
        if key in known:
            if known[key] != clean:
                differences.append(key)
            continue
        known[key] = clean
        additions.append(clean)
    if not additions:
        return profile, differences, 0
    return {**profile, "findings": [*profile.get("findings", []), *additions]}, differences, len(additions)


def merge_sourced(existing, incoming):
    """Keep established values and return the paths of conflicting facts."""
    previous_sources = dict(source_ids(existing))
    identifiers = {key for key, url in source_ids(incoming) if previous_sources.get(key, url) == url}
    evidence = incoming.get("evidence", {})
    sections = evidence.get("sections", {}) if isinstance(evidence, dict) else {}
    if isinstance(sections, dict):
        sections = {field: refs.get("sources", refs.get("source")) if isinstance(refs, dict) else refs
                    for field, refs in sections.items()}
    cited_paths = {field for field, refs in sections.items() if isinstance(refs, list)
                   and refs and all(isinstance(ref, str) and ref in identifiers for ref in refs)
                   } if isinstance(sections, dict) else set()
    incoming, _ = game_data(incoming) if incoming["schema"] == GAME else (incoming, None)
    clashes = []

    def is_cited(row):
        evidence = row.get("evidence")
        proof = evidence if isinstance(evidence, dict) else row
        mark = next((proof[key] for key in ("claim_status", "basis", "evidence", "classification", "confidence")
                     if isinstance(proof.get(key), str)), None)
        refs = proof.get("sources", proof.get("source", ()))
        return mark in (None, "source_backed", "source_supported", "documented_unverified") and any(
            ref in identifiers or ref.startswith(("https://", "http://")) for ref in strings(refs))

    def merge(old, new, path=(), cited=False):
        if type(old) is type(new) and old == new:
            return old
        if isinstance(old, dict) and isinstance(new, dict):
            local = bool(path) and is_cited(new)
            fields = {}
            for key, value in new.items():
                field = (*path, key)
                supported = cited or local or ".".join(field) in cited_paths or field in source_paths
                if key in old:
                    fields[key] = merge(old[key], value, field, supported and field not in source_paths)
                elif field == ("editions",) and isinstance(value, list):
                    additions = [row for row in value if isinstance(row, dict) and is_cited(row)]
                    if additions:
                        fields[key] = additions
                elif supported and (field not in source_paths or field == ("entries",)
                                    or any(url.startswith(("https://", "http://")) for url in strings(value))):
                    fields[key] = value
            return {**old, **fields}
        if isinstance(old, list) and isinstance(new, list):
            if path == ("editions",):
                by_id = {row["id"]: row for row in old}
                for row in new:
                    if row["id"] in by_id:
                        by_id[row["id"]] = merge(by_id[row["id"]], row, (*path, row["id"]), is_cited(row))
                    elif is_cited(row):
                        by_id[row["id"]] = row
                return list(by_id.values())
            if path in (("sources",), ("source_references",), ("evidence", "sources"), ("entries",)):
                def key(row):
                    if isinstance(row, dict):
                        return row.get("id") or row.get("ref") or row.get("url")
                    return row if isinstance(row, str) else None
                known = {key(row): row for row in old}
                additions = []
                for row in new:
                    if path != ("entries",) and not any(
                            url.startswith(("https://", "http://")) for url in strings(row)):
                        continue
                    identifier = key(row)
                    if identifier in known:
                        if known[identifier] != row:
                            clashes.append(".".join((*path, str(identifier))))
                    elif identifier:
                        additions.append(row)
                        known[identifier] = row
                return old + additions
        clashes.append(".".join(path))
        return old

    scheme = incoming["schema"]
    if scheme == MEDIA and incoming.get("sources"):
        cited_paths.update(("facts", "file_extensions"))
    source_paths = {("evidence",), ("evidence", "sources"), ("source_references",), ("sources",)}
    if scheme in (BIBLE, REGISTER, *RESEARCH_SCHEMAS.values()):
        source_paths.add(("entries",))
    require(scheme in (GAME, BIBLE, REGISTER, MEDIA, *RESEARCH_SCHEMAS.values()) and existing["schema"] == scheme,
            "cannot merge different profile schemas")
    return merge(existing, incoming), sorted(set(clashes))


def import_profiles(root, inbound, patterns, replace=False, allowed=None, *,
                    merge_conflicts=None, findings=None):
    current = file_snapshot(root)
    # Validate the current inventory, including the hashes, before changing it.
    before = verify(current, patterns, allowed)
    existing = {row["id"]: row for row in before["profiles"]}
    conflicts = sorted(identifier for identifier in inbound if identifier in existing)
    require(replace or merge_conflicts is not None or not conflicts,
            "ID conflicts (use --merge or --replace): " + ", ".join(conflicts))
    if merge_conflicts is not None:
        inbound = dict(inbound)
        for identifier in conflicts:
            path, obj = inbound[identifier]
            require(existing[identifier]["path"] == path, f"existing profile has another path: {identifier}")
            merged, merge_conflicts[identifier] = merge_sourced(json_object(current[path]), obj)
            inbound[identifier] = path, merged
    if findings:
        inbound = dict(inbound)
        for identifier, rows in findings.items():
            if identifier not in inbound:
                require(identifier in existing, f"finding refers to missing profile: {identifier}")
                path = existing[identifier]["path"]
                profile = json_object(current[path])
            else:
                path, profile = inbound[identifier]
            merged, clashes, count = add_findings(profile, rows)
            if count:
                inbound[identifier] = path, merged
            if clashes and merge_conflicts is not None:
                merge_conflicts.setdefault(identifier, []).extend(f"findings.{key}" for key in clashes)
    game_profiles = {key: json_object(current[row["path"]]) for key, row in existing.items()
                     if row["kind"] in KINDS}
    incoming_games = {identifier: obj for identifier, (_, obj) in inbound.items() if obj.get("schema") == GAME}
    game_profiles.update(incoming_games)
    compacted, counts = compact_games(game_profiles, incoming_games)
    updates = {}
    for identifier, (path, obj) in inbound.items():
        if identifier in existing:
            require(existing[identifier]["path"] == path, f"existing profile has another path: {identifier}")
        else:
            require(path not in current, f"target already exists: {path}")
        require(path not in updates, f"duplicate target path: {path}")
        updates[path] = blob(compacted.get(identifier, obj))
        counts.setdefault(identifier, Counter())
    merged = {path: data for path, data in current.items() if path not in GENERATED}
    merged.update(updates)
    generated, _ = manifests(merged, patterns, allowed)
    updates.update(generated)
    write_changes(root, updates, current)
    return conflicts, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("return_dir", type=Path)
    parser.add_argument("--patterns", type=Path, required=True, help="external private-pattern file")
    parser.add_argument("--allow", type=Path, help="external scoped allowlist")
    parser.add_argument("--root", type=Path, default=ROOT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--merge", action="store_true", help="add sourced facts while keeping existing values")
    mode.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        source = args.return_dir.resolve(strict=True)
        require(root.is_dir() and source.is_dir() and not source.is_relative_to(root),
                "expected a repository and a return directory outside it")
        files = read_return(source)
        inbound, reductions = collect_candidates(files)
        parents, findings, rejected = engine_research(files)
        for identifier, candidate in parents.items():
            inbound.setdefault(identifier, candidate)
        conflicts = {} if args.merge else None
        with writer_lock(root):
            replaced, counts = import_profiles(root, inbound, load_patterns(args.patterns), args.replace,
                                               load_allow(args.allow), merge_conflicts=conflicts,
                                               findings=findings if args.merge else None)
    except (Invalid, OSError, UnicodeError, RecursionError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    for identifier, dropped in reductions.items():
        counts[identifier].update(dropped)
    total = sum(counts.values(), Counter())
    dropped = ", ".join(f"{name}={count}" for name, count in sorted(total.items())) or "none"
    print(f"Imported {len(inbound) - len(replaced)}. "
          f"{'Merged' if args.merge else 'Replaced'} {len(replaced)}. Dropped: {dropped}.")
    for identifier, fields in sorted((conflicts or {}).items()):
        print(f"Conflict {identifier}: kept existing values at {', '.join(fields) or 'no differing fields'}.")
    for key, reason in rejected:
        print(f"Skipped {key}: {reason}.")
    for identifier in sorted(inbound):
        print(f"{identifier} ({counts[identifier].total()} drops)")


if __name__ == "__main__":
    main()
