"""Shared data and integrity checks for the profile repository."""

import hashlib
import json
import os
from contextlib import contextmanager
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path, PurePosixPath
import re
import tempfile

from compaction import BOILERPLATE_FIELDS, boilerplate_matches, game_data, overlay


ROOT = Path(__file__).resolve().parents[1]
GAME = "said.game.profile.v1"
BIBLE = "said.bible.layer.v1"
EVIDENCE = "said.game.evidence-index.v1"
REGISTER = "said.locale.register.v1"
MEDIA = "said.media.format.v1"
PRONUNCIATION = "said.locale.pronunciation.v1"
MODEL_REGISTRY = "said.model.registry.v1"
LOCALE_RESEARCH = "said.locale.research.v1"
RESEARCH_SCHEMAS = {
    "pronunciation": PRONUNCIATION, "model_registry": MODEL_REGISTRY, "locale_research": LOCALE_RESEARCH,
}
KINDS = {"engine": "engines", "middleware": "middleware", "platform": "platforms", "title": "titles"}
ENGINES = set("""
    unreal-3 unreal-4 unreal-5 unity rockstar-rage re-engine mt-framework
    source source-2 goldsrc creation gamebryo frostbite decima id-tech openjk cryengine
    redengine anvil dunia foundation glacier luminous dragon-engine fox-engine
    hedgehog-engine divinity odyssey-aurora scumm westwood sci renpy rpg-maker
    gamemaker xna-fna custom godot kirikiri adventure-game-studio
    dark-engine kex unreal-1 revolution-sword grime virtools infinity-engine
    cocos2d-x phyreengine telltale-tool quantic-dream
    snowdrop disrupt ubiart
""".split())
MIDDLEWARE = set("wwise fmod cri-adx2 cri-usm cri-middleware bink miles xact".split())
PLATFORMS = set("""
    psx ps2 ps3 ps4 ps5 psp psvita 3ds gamecube gba n64 nds switch wii wiiu
    dreamcast saturn xbox-one-series xbox360
""".split())
LEVELS = set("universe franchise continuity line work edition localization_line".split())
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
BIBLE_ID = re.compile(r"[a-zA-Z0-9]+(?:[-_:][a-zA-Z0-9]+)*")
LANGUAGE_TAG = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{1,8})*")
ENTRY_EVIDENCE = ("source_backed", "inference", "unverified")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
SHA = re.compile(r"[0-9a-f]{64}")
GENERATED = {"index.json", "SHA256SUMS"}
PRIVATE = re.compile(
    r"(?<![\w/])[a-z]:[\\/]|(?:^|[\s\"'])\\\\[a-z0-9_.-]+[\\/]"
    r"|\\users[\\/]|(?<![:/\w])/[u]sers/|\b[f]ile://"
    r"|(?<![\w./-])(?:[d]ocuments|[b]itbucket)[\\/]|\bhk-[0-9a-f]{8,}\b",
    re.IGNORECASE,
)


class Invalid(ValueError):
    """Data failed a repository check."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def blob(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_object(data):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate JSON key")
            result[key] = value
        return result

    def bad_constant(_):
        raise Invalid("invalid JSON number constant")

    try:
        value = json.loads(data, object_pairs_hook=pairs, parse_constant=bad_constant)
    except (UnicodeError, RecursionError, ValueError) as error:
        raise Invalid(f"invalid JSON ({error})") from None
    require(isinstance(value, dict), "JSON document must be an object")
    return value


def file_snapshot(root, *, skip=()):
    """Read regular files without following links or Windows reparse points."""
    data = {}
    for folder, dirs, names in os.walk(root, followlinks=False, onerror=_raise):
        directory = Path(folder)
        if directory == root:
            if ".git" in dirs:
                dirs.remove(".git")
            if ".git" in names:
                names.remove(".git")
        if directory == root / "site" and "dist" in dirs:
            require(not (directory / "dist").is_symlink()
                    and not getattr((directory / "dist").lstat(), "st_file_attributes", 0) & 0x400,
                    "site/dist: links and reparse points are forbidden")
            dirs.remove("dist")
        for name in sorted(dirs + names):
            path = directory / name
            relative = path.relative_to(root).as_posix()
            info = path.lstat()
            require(not path.is_symlink() and not getattr(info, "st_file_attributes", 0) & 0x400,
                    f"{relative}: links and reparse points are forbidden")
            if name in names and relative not in skip:
                require(path.is_file(), f"{relative}: expected a regular file")
                data[relative] = path.read_bytes()
    return data


def _raise(error):
    raise error


def load_patterns(path):
    patterns = tuple(dict.fromkeys(line.strip().casefold() for line in
                                   path.read_text(encoding="utf-8-sig").splitlines() if line.strip()))
    require(patterns, "the external pattern list is empty")
    return patterns


def load_allow(path):
    allowed = {}
    if path is None:
        return allowed
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        columns = line.split("\t")
        require(len(columns) == 2, f"invalid scoped allowlist line {number}")
        pattern, scope = (column.strip() for column in columns)
        require(pattern and all(part not in ("", ".", "..") for part in scope.split("/"))
                and not any(mark in scope for mark in ("\\", ":")), f"invalid scoped allowlist line {number}")
        allowed.setdefault(pattern.casefold(), set()).add(scope)
    return allowed


@lru_cache(maxsize=2048)
def scope_matches(path, scope):
    def match(parts, rules):
        if not rules:
            return not parts
        if rules[0] == "**":
            return match(parts, rules[1:]) or bool(parts and match(parts[1:], rules))
        return bool(parts and fnmatchcase(parts[0], rules[0]) and match(parts[1:], rules[1:]))

    return match(path.split("/"), scope.split("/"))


@lru_cache(maxsize=2048)
def whole_pattern(pattern):
    return re.compile(r"(?<!\w)" + re.escape(pattern) + r"(?!\w)")


def check_patterns(path, text, patterns, allowed=None):
    folded = text.casefold()
    for number, pattern in enumerate(patterns, 1):
        if pattern in folded and whole_pattern(pattern).search(folded):
            scopes = allowed.get(pattern, ()) if allowed else ()
            require(any(scope_matches(path, scope) for scope in scopes),
                    f"{path}: private pattern matched (entry {number})")


def reviewed_scopes(data, patterns, allowed):
    """Project existing source approvals onto the exact reviewed catalog only."""
    if not allowed or not patterns:
        return allowed
    current = digest(data)
    with_franchises = {
        "8c2d2b03e9776b7b99564cfe23c5a401fdb2fa09e919de00cf638b50c51c2021",
        "d6a513f97b7c0e3b64d9a9974051451d910a4efb83ca79c4f28ea481f1ffdcf4",
    }
    if current not in {
            *with_franchises,
            "ddf6f3fd96bdf4784dd97388d15b1912ea2cc667519e37471dbaffe7d9946bcc",
            "28183747f06fd569d0eb030218ae874c1d162ca515237367c99d50f4bde2e920",
            "dd3dde1d8261bd383f71eee7b7696d0b10600cb2d06c5e4ce7a37515c4e00d4f",
    }:
        return allowed
    result = dict(allowed)
    catalog = json_object(data)
    folded = data.decode().casefold()
    for term, scopes in allowed.items():
        if term not in patterns or term not in folded:
            continue
        match = whole_pattern(term)
        hits = [(row["path"], key, title) for row in catalog["profiles"]
                for work in [row.get("work", {})]
                for key, title in [("title", work.get("title")), *work.get("editions", {}).items()]
                if title and match.search(title.casefold())]
        if current in with_franchises:
            hits.extend((f"bibles/{key}/franchise.json", "franchise", title)
                        for key, title in catalog["bible_franchises"].items()
                        if match.search(title.casefold()))
        signature = hashlib.sha256(json.dumps(hits, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        if signature not in {
            "8c703af42f66d63a3350f8d69ab8f25671b43327d825f83d9f1e274658fef092",
            "20a94e9fe28105145b8715f217c13f6960a13e4791223bfae20420fb92cd0f84",
            "0980aee85df12fc56f51025ab729c1d9346ad94d7756238e6dbd6b6af530937e",
        } or not all(any(scope_matches(path, scope) for scope in scopes) for path, _, _ in hits):
            continue
        # Reject any extra match, including keys and non-title metadata.
        if len(match.findall(folded)) == sum(len(match.findall(t.casefold())) for _, _, t in hits):
            result[term] = set(scopes) | {"index.json"}
    return result


def check_private(path, data, patterns, decoded=None, allowed=None):
    # Inspect the filename, the raw text and decoded JSON strings including keys.
    text = data.decode("utf-8", errors="replace")
    views = [path, text]
    if decoded is not None:
        views.extend(strings(decoded))
    require(not any(PRIVATE.search(view) for view in views), f"{path}: private path or identifier")
    if path == "index.json":
        allowed = reviewed_scopes(data, patterns, allowed)
    check_patterns(path, "\0".join(views), patterns, allowed)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        yield from value
        for child in value.values():
            yield from strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)


def check_boilerplate(text, decoded=None):
    if decoded is not None:
        for value in strings(decoded):
            require(not boilerplate_matches(value), "data boilerplate")

        def check_fields(value):
            if isinstance(value, dict):
                require(not BOILERPLATE_FIELDS.intersection(value), "data boilerplate field")
                for child in value.values():
                    check_fields(child)
            elif isinstance(value, list):
                for child in value:
                    check_fields(child)

        check_fields(decoded)
    require(not boilerplate_matches(text), "data boilerplate")


def claim_references(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"claim", "claim_ids", "evidence_claims"}:
                require(isinstance(child, (str, list)), "invalid claim reference")
                refs = [child] if isinstance(child, str) else child
                require(all(isinstance(ref, str) for ref in refs), "invalid claim reference list")
                yield from refs
            else:
                yield from claim_references(child)
    elif isinstance(value, list):
        for child in value:
            yield from claim_references(child)


def game_path(kind, identifier):
    base = f"games/{KINDS[kind]}/{identifier}"
    return f"{base}/profile.json" if kind == "title" else f"{base}.json"


def valid_parents(parents):
    return (isinstance(parents, list) and all(isinstance(item, str) and re.fullmatch(
        r"(?:engine|middleware|platform):[a-z0-9]+(?:-[a-z0-9]+)*", item) for item in parents)
        and len(parents) == len(set(parents)))


def validate_game(obj):
    kind, identifier, version = (obj.get(key) for key in ("kind", "profile_id", "profile_version"))
    require(obj.get("schema") == GAME, "unknown game profile schema")
    require(isinstance(kind, str) and kind in KINDS, "unknown game profile kind")
    require(isinstance(identifier, str) and ID.fullmatch(identifier), "invalid profile ID")
    require(isinstance(version, str) and VERSION.fullmatch(version), "invalid profile version")
    parents = obj.get("inherits", [])
    require(valid_parents(parents), "invalid or duplicate inheritance reference")
    if kind == "engine":
        require(identifier in ENGINES, "noncanonical engine ID")
    if kind == "middleware":
        require(identifier in MIDDLEWARE, "noncanonical middleware ID")
    if kind == "platform":
        require(identifier in PLATFORMS, "noncanonical platform ID")
    if kind == "title":
        title = obj.get("title")
        require(isinstance(title, dict) and isinstance(title.get("game_id"), str)
                and ID.fullmatch(title["game_id"]) and isinstance(title.get("display_name"), str)
                and title["display_name"].strip(), "title identity required")
        require(parents and any(parent.startswith(("engine:", "platform:")) for parent in parents),
                "title requires an engine or platform parent")
        for field in ("build_identity", "assets"):
            require(field not in obj or isinstance(obj[field], dict), f"invalid title {field}")
        if "editions" in obj:
            editions = obj["editions"]
            require(isinstance(editions, list) and all(isinstance(row, dict)
                    and isinstance(row.get("id"), str) and ID.fullmatch(row["id"])
                    and isinstance(row.get("differences"), dict) and valid_parents(row.get("inherits", []))
                    and row.get("inheritance_mode", "extend") in ("extend", "replace") for row in editions),
                    "invalid edition differences")
            require(len({row["id"] for row in editions}) == len(editions), "duplicate edition ID")
    require(parents or any(isinstance(obj.get(key), (dict, list, str)) and obj[key] for key in
                ("evidence", "sources", "source_references", "assets", "disc", "variants")),
            "format evidence required")
    return f"{kind}:{identifier}", kind, version, parents


def has_source(source):
    sources = source if isinstance(source, list) else [source]
    return bool(sources) and all(isinstance(item, dict) and any(
        isinstance(item.get(key), str) and item[key].strip() for key in ("ref", "url")) for item in sources)


def original_language_roles(work):
    roles = {}
    records = work.get("original_languages", [])
    require(isinstance(records, list), "original languages must be a list of sourced roles")
    for row in records:
        require(isinstance(row, dict), "invalid original language record")
        role, locales = row.get("role"), row.get("locales")
        require(role in ("recording", "source_script", "localization_reference", "initial_release_audio", "original_audio")
                and role not in roles and isinstance(locales, list) and locales
                and all(isinstance(locale, str) and LANGUAGE_TAG.fullmatch(locale) for locale in locales)
                and len(set(locales)) == len(locales) and has_source(row.get("source")),
                "invalid or duplicate original language role")
        roles[role] = locales
    if not roles:
        legacy = work.get("original_locale") or work.get("original_language")
        if isinstance(legacy, str) and LANGUAGE_TAG.fullmatch(legacy) and has_source(work.get("source")):
            roles["unspecified"] = [legacy]
    return roles


def _search_titles(record):
    keys = ("title_en", "title", "title_original", "title_ja", "title_ko", "title_zh", "title_de")
    return [value for key in keys if isinstance(value := record.get(key), str) and value.strip()]


def work_search_record(work, roles):
    names = _search_titles(work)
    title = names[0] if names else None
    medium = work.get("medium")
    if not all(isinstance(value, str) and value.strip() for value in (title, medium)):
        return None
    if isinstance(work.get("aliases"), list):
        names.extend(work["aliases"])
    editions = {}
    declared_editions = work.get("editions")
    for edition in declared_editions if isinstance(declared_editions, list) else ():
        if isinstance(edition, str):
            editions[edition.removeprefix("edition:")] = edition.removeprefix("edition:")
        elif isinstance(edition, dict) and isinstance(edition.get("id"), str):
            labels = _search_titles(edition)
            editions[edition["id"]] = labels[0] if labels else edition["id"]
    row = {"title": title, "medium": medium}
    aliases = sorted({value for value in names if isinstance(value, str) and value.strip() and value != title})
    if aliases:
        row["aliases"] = aliases
    if roles:
        row["original_languages"] = roles
    if editions:
        row["editions"] = editions
    if type(work.get("year")) is int:
        row["year"] = work["year"]
    if isinstance(work.get("continuities"), list):
        row["continuities"] = [value for value in work["continuities"] if isinstance(value, str)]
    return row


def validate_layer(obj, franchise, entry_ids):
    require(obj.get("schema") == BIBLE, "unknown Bible layer schema")
    layer = obj.get("layer")
    require(isinstance(layer, dict), "missing Bible layer")
    identifier = layer.get("id")
    require(isinstance(identifier, str) and BIBLE_ID.fullmatch(identifier), "invalid Bible layer ID")
    require(layer.get("level") in LEVELS, "unknown Bible layer level")
    revision = layer.get("revision")
    require(type(revision) is int and revision > 0, "positive Bible layer revision required")
    parents = layer.get("parents", [])
    require(isinstance(parents, list) and all(isinstance(parent, str) and BIBLE_ID.fullmatch(parent)
            for parent in parents) and len(set(parents)) == len(parents), "invalid Bible parents")
    entries = obj.get("entries", [])
    require(isinstance(entries, list), "missing Bible entries")
    for entry in entries:
        require(isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"]
                and isinstance(entry.get("kind"), str) and entry["kind"], "invalid Bible entry")
        require(entry.get("status") in ("confirmed", "candidate"), "invalid Bible entry status")
        require(entry.get("evidence") in ENTRY_EVIDENCE, "invalid Bible entry evidence")
        require(has_source(entry.get("source")), "Bible entry needs source")
        key = franchise, entry["id"]
        require(key not in entry_ids, f"duplicate Bible entry ID within {franchise}: {entry['id']}")
        entry_ids.add(key)
        if entry["kind"] == "localization_decision":
            require(all(isinstance(entry.get(field), str) and entry[field] for field in
                        ("locale", "localization_line", "target")), "incomplete localization decision")
    return f"bible:{franchise}:{identifier}", "bible", revision, [
        f"bible:{franchise}:{parent}" for parent in parents
    ]


def validate_register(obj):
    locale, variant, category = (obj.get(key) for key in ("locale", "variant", "category"))
    require(obj.get("schema") == REGISTER and isinstance(locale, str) and LANGUAGE_TAG.fullmatch(locale)
            and variant in ("general", "dub") and isinstance(category, str) and ID.fullmatch(category),
            "invalid register identity")
    entries = obj.get("entries")
    require(isinstance(entries, list) and entries, "register requires entries")
    ids = set()
    for row in entries:
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and ID.fullmatch(row["id"])
                and row["id"] not in ids, "invalid or duplicate register entry ID")
        require(row.get("evidence") in ENTRY_EVIDENCE, "invalid register evidence")
        require(has_source(row.get("source")), "register entry needs source")
        require(any(row.get(key) for key in ("form", "standard", "reduced", "value", "spellings")),
                "register entry needs a form or value")
        require("spellings" not in row or isinstance(row["spellings"], list)
                and all(isinstance(form, str) and form for form in row["spellings"]),
                "invalid register spellings")
        ids.add(row["id"])
    return f"register:{locale}:{variant}:{category}", f"locales/{locale}/{variant}/{category}.json"


def validate_research(kind, obj):
    require(obj.get("schema") == RESEARCH_SCHEMAS[kind], f"unknown {kind} schema")
    key = obj.get("id")
    require(isinstance(key, str) and ID.fullmatch(key), f"invalid {kind} identity")
    locale = obj.get("locale")
    if kind == "pronunciation" or locale is not None:
        require(isinstance(locale, str) and LANGUAGE_TAG.fullmatch(locale), f"invalid {kind} locale")
    if kind == "pronunciation":
        identifier, path = f"pronunciation:{locale}:{key}", f"locales/{locale}/pronunciation/{key}.json"
    elif kind == "model_registry":
        family = obj.get("family")
        require(family in ("registry", "asr", "g2p") and locale is None, "invalid model registry family")
        identifier, path = f"model-registry:{family}:{key}", f"models/{family}/{key}.json"
    else:
        suffix = f"{key}-{locale.lower()}" if locale else key
        identifier, path = f"locale-research:{suffix}", f"locales/_shared/{suffix}.json"
    entries = obj.get("entries")
    require(isinstance(entries, list) and entries, f"{kind} requires entries")
    ids = set()
    for row in entries:
        require(isinstance(row, dict) and isinstance(row.get("id"), str) and BIBLE_ID.fullmatch(row["id"])
                and row["id"] not in ids, f"invalid or duplicate {kind} entry ID")
        require(row.get("evidence") in ENTRY_EVIDENCE, f"invalid {kind} evidence")
        require(has_source(row.get("source")), f"{kind} entry needs source")
        facts = row.get("facts")
        require(isinstance(facts, dict) and facts, f"{kind} entry needs structured facts")
        if kind == "pronunciation":
            require(any(facts.get(field) for field in ("spoken", "ipa", "reading", "rule", "pattern",
                                                        "form", "value", "examples", "output", "expansion")),
                    "pronunciation entry needs a reading or rule")
        ids.add(row["id"])
    return identifier, path


def validate_media(obj):
    identifier = obj.get("format_id")
    require(obj.get("schema") == MEDIA and isinstance(identifier, str)
            and re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", identifier)
            and isinstance(obj.get("category"), str) and re.fullmatch(r"[a-z][a-z0-9_-]*", obj["category"])
            and isinstance(obj.get("name"), str) and obj["name"].strip(), "invalid media identity")
    urls = obj.get("sources")
    require(isinstance(urls, list) and urls and all(isinstance(url, str)
            and re.fullmatch(r"https?://[^\s]+", url) for url in urls), "media format needs source URLs")
    extensions = obj.get("file_extensions", [])
    require(isinstance(extensions, list) and all(isinstance(ext, str)
            and re.fullmatch(r"\.[a-zA-Z0-9]+", ext) for ext in extensions), "invalid media extensions")
    require(isinstance(obj.get("facts"), dict) and obj["facts"], "media format needs structured facts")
    if obj["category"] == "image_localization_tools":
        tools = obj["facts"].get("tools")
        require(isinstance(tools, list) and tools, "image catalog needs tools")
        ids = set()
        for row in tools:
            require(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]
                    and row["id"] not in ids and isinstance(row.get("name"), str) and row["name"],
                    "invalid or duplicate image tool")
            indexes = row.get("source_indexes")
            require(isinstance(indexes, list) and indexes
                    and all(type(index) is int and 0 <= index < len(urls) for index in indexes),
                    "image tool needs valid source indexes")
            ids.add(row["id"])
    return f"media:{identifier}", f"media/{identifier}.json"


def tensor_header(data):
    widths = {"BOOL": 1, "U8": 1, "I8": 1, "I16": 2, "U16": 2, "F16": 2, "BF16": 2,
              "I32": 4, "U32": 4, "F32": 4, "I64": 8, "U64": 8, "F64": 8}
    length = int.from_bytes(data[:8], "little")
    end = 8 + length
    require(0 < length <= 100_000_000 and end <= len(data) and data[8:9] == b"{",
            "invalid safetensors header")
    header = json_object(data[8:end])
    require(header and "__metadata__" not in header, "expected tensors without arbitrary metadata")
    offsets = []
    for tensor in header.values():
        require(isinstance(tensor, dict) and set(tensor) == {"dtype", "shape", "data_offsets"},
                "invalid tensor descriptor")
        dtype, shape, span = tensor["dtype"], tensor["shape"], tensor["data_offsets"]
        require(isinstance(dtype, str) and dtype in widths and isinstance(shape, list)
                and isinstance(span, list) and len(span) == 2
                and all(type(n) is int and n >= 0 for n in shape + span), "invalid tensor dimensions")
        size = widths[dtype]
        for dimension in shape:
            size *= dimension
        require(span[1] - span[0] == size, "tensor byte size mismatch")
        offsets.append(span)
    cursor = 0
    for first, last in sorted(offsets):
        require(first == cursor, "gap or overlap in tensor payload")
        cursor = last
    require(cursor == len(data) - end, "unexpected trailing tensor data")
    return header


SKILL_PATHS = {
    f".agents/skills/said-profiles-{name}/SKILL.md"
    for name in ("lookup", "game", "bible")
}


def classify(path):
    if path in SKILL_PATHS or (path.startswith(".claude/") and path.replace(".claude/", ".agents/", 1) in SKILL_PATHS):
        return "text"
    parts = PurePosixPath(path).parts
    suffix = PurePosixPath(path).suffix
    if path in GENERATED or path in {
        ".gitattributes", ".gitignore", ".github/workflows/pages.yml", "site/build.py", "site/config.json",
        "site/src/shell.html", "site/src/style.css", "site/src/app.js", "site/src/entry.js",
        "site/src/i18n/de.json", "site/src/i18n/en.json",
    }:
        return "text"
    if path in ('docs/catalog-workflow.svg', 'docs/said-profiles.svg', 'docs/said-profiles-identity.svg'):
        return "text"
    if len(parts) == 1 and path in {"README.md", "CONTRIBUTING.md", "AGENTS.md", "LICENSE"}:
        return "text"
    if len(parts) == 2 and parts[0] == "tools" and re.fullmatch(r"[a-z_]+\.py", parts[1]):
        return "text"
    if len(parts) == 3 and parts[0] == "games" and parts[1] in {"engines", "middleware", "platforms"} and suffix == ".json":
        return "game"
    if len(parts) == 4 and parts[:2] == ("games", "titles") and ID.fullmatch(parts[2]):
        if parts[-1] in ("profile.json", "evidence-index.json", "README.md"):
            return {"profile.json": "game", "evidence-index.json": "evidence", "README.md": "text"}[parts[-1]]
    if len(parts) >= 3 and parts[0] == "bibles" and ID.fullmatch(parts[1]):
        if suffix == ".json":
            require(all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", part)
                        for part in (*parts[2:-1], PurePosixPath(path).stem)), f"{path}: invalid Bible path")
            return "bible"
        if len(parts) == 3 and parts[-1] == "INDEX.md":
            return "text"
    if path == "locales/README.md" or (len(parts) == 3 and parts[0] == "models"
                                      and ID.fullmatch(parts[1]) and parts[-1] == "MODEL-CARD.md"):
        return "text"
    if len(parts) == 4 and parts[0] == "locales" and parts[2] == "pronunciation" and suffix == ".json":
        return "pronunciation"
    if len(parts) == 3 and parts[:2] == ("locales", "_shared") and suffix == ".json":
        return "locale_research"
    if len(parts) == 3 and parts[0] == "models" and parts[1] in ("registry", "asr", "g2p") and suffix == ".json":
        return "model_registry"
    if len(parts) == 4 and parts[0] == "locales" and suffix == ".json":
        return "register"
    if len(parts) == 2 and parts[0] == "media" and suffix == ".json":
        return "media"
    if len(parts) == 3 and parts[0] == "models" and ID.fullmatch(parts[1]) and suffix == ".safetensors":
        require(ID.fullmatch(PurePosixPath(path).stem), f"{path}: invalid checkpoint ID")
        return "model"
    if (len(parts) == 4 and parts[:2] == ("community", "dubmods") and suffix == ".json"
            and (parts[2] == "_examples" or ID.fullmatch(parts[2])) and ID.fullmatch(PurePosixPath(path).stem)):
        return "dubmod"
    raise Invalid(f"{path}: forbidden file type or location")


def graph_check(records):
    visited, visiting = set(), set()

    def visit(identifier):
        require(identifier in records, f"unresolved inheritance: {identifier}")
        require(identifier not in visiting, f"inheritance cycle: {identifier}")
        if identifier in visited:
            return
        visiting.add(identifier)
        for parent in records[identifier].get("inherits", []):
            visit(parent)
        visiting.remove(identifier)
        visited.add(identifier)

    for identifier in records:
        visit(identifier)


def game_dependencies(profiles):
    missing = set()
    for profile in profiles.values():
        missing.update(set(profile.get("inherits", [])) - profiles.keys())
        for edition in profile.get("editions", []):
            missing.update(set(edition.get("inherits", [])) - profiles.keys())
    require(not missing, "unresolved inheritance: " + ", ".join(sorted(missing)))
    graph_check(profiles)


def franchise_title(obj, franchise):
    """Use a unique, confirmed legacy label only when the root title is absent."""
    metadata = obj.get("franchise")
    title = metadata.get("title_en") if isinstance(metadata, dict) else None
    if isinstance(title, str) and title.strip():
        return title
    labels = set()
    for entry in [obj["layer"], *obj.get("entries", [])]:
        if (entry.get("status") != "confirmed" or entry.get("evidence") != "source_backed"
                or not has_source(entry.get("source"))):
            continue
        if entry is obj["layer"]:
            if entry.get("scope_defaults", {}).get("franchise") != franchise:
                continue
            subject = entry
        else:
            subject = entry.get("subject")
            if (entry.get("kind") != "franchise" or not isinstance(subject, dict)
                    or subject.get("type") != "franchise" or subject.get("id") != franchise):
                continue
        label = subject.get("label_en")
        if isinstance(label, str) and label.strip():
            labels.add(label.strip())
    return next(iter(labels)) if len(labels) == 1 else None


def make_catalog(files, patterns, allowed=None):
    from dubmod import EXAMPLES, validate_dubmod

    for skill in sorted(SKILL_PATHS):
        mirror = skill.replace(".agents/", ".claude/", 1)
        if skill in files or mirror in files:
            require(skill in files and files[skill] == files.get(mirror), f"{skill}: skill copies differ")
    records, game_ids, entry_ids, evidence, models, titles, layers = {}, set(), set(), {}, {}, {}, set()
    dubmods = {}
    games = {}
    bible_languages = {}
    bible_franchises = {}

    def add(path, identifier, kind, version, parents):
        require(identifier not in records, f"{path}: duplicate ID {identifier}")
        records[identifier] = dict(id=identifier, kind=kind, version=version, path=path,
                                   sha256=digest(files[path]), size=len(files[path]))
        if parents:
            records[identifier]["inherits"] = parents

    diagrams = {'docs/said-profiles-identity.svg': '861fe2c14022a24627750c7e776bc2298d8ab59b75eaccddb1c83254ad609b08', 'docs/catalog-workflow.svg': '08a1296c556f30a9c1ca224edb933583cac035bb5a1587341c3efb348bda18dc', 'docs/said-profiles.svg': '9a14a2a0a247ec7df8b4959ae8e5f868d57d14ebc253472ae0d724ad7abee1f4'}
    for path, data in sorted(files.items()):
        if path in diagrams:
            require(digest(data) == diagrams[path], "Unexpected documentation diagram")
        category = classify(path)
        try:
            obj = json_object(data) if path.endswith(".json") else None
            if category == "model":
                header = tensor_header(data)
                # Apply path checks to the header and word matching to the payload.
                length = int.from_bytes(data[:8], "little")
                check_private(path, data[8:8 + length], patterns, header, allowed)
                check_patterns(path, data[8 + length:].decode("utf-8", errors="replace"),
                               patterns, allowed)
            else:
                decoded_text = data.decode("utf-8")
                check_private(path, data, patterns, obj, allowed)
                if path != "LICENSE" and (obj is not None or path.endswith(".md")):
                    check_boilerplate(decoded_text, obj)
            if category == "game":
                identifier, kind, version, parents = validate_game(obj)
                key = obj["profile_id"]
                require(key not in game_ids, f"duplicate game profile ID {key}")
                game_ids.add(key)
                require(path == game_path(kind, key), "profile path does not match ID")
                add(path, identifier, kind, version, parents)
                games[identifier] = obj
                if kind == "title":
                    titles[key] = obj
            elif category == "bible":
                parts = path.split("/")
                franchise = parts[1]
                identifier, kind, version, parents = validate_layer(obj, franchise, entry_ids)
                if path == f"bibles/{franchise}/franchise.json":
                    require(obj["layer"]["level"] == "franchise", "invalid Bible franchise root")
                    layers.add(franchise)
                    display = franchise_title(obj, franchise)
                    if display:
                        bible_franchises[franchise] = display
                add(path, identifier, kind, version, parents)
                if len(parts) == 4 and parts[2] == "works" and isinstance(obj.get("work"), dict):
                    roles = original_language_roles(obj["work"])
                    if obj["work"].get("id") == PurePosixPath(path).stem:
                        if work := work_search_record(obj["work"], roles):
                            records[identifier]["work"] = work
                    summary = bible_languages.setdefault(franchise, {"works": 0, "with_evidence": 0, "roles": {}})
                    summary["works"] += 1
                    summary["with_evidence"] += bool(roles)
                    for role, locales in roles.items():
                        counts = summary["roles"].setdefault(role, {})
                        for locale in locales:
                            counts[locale] = counts.get(locale, 0) + 1
            elif category == "dubmod":
                dubmods[path] = obj
            elif category == "evidence":
                evidence[path.split("/")[2]] = (path, obj)
            elif category in ("register", "media"):
                identifier, expected = (validate_register if category == "register" else validate_media)(obj)
                require(path == expected, "record location does not match identity")
                add(path, identifier, category, 1, [])
            elif category in RESEARCH_SCHEMAS:
                identifier, expected = validate_research(category, obj)
                require(path == expected, "record location does not match identity")
                add(path, identifier, category, 1, [])
            elif category == "model":
                models[path] = path.split("/")[1]
        except (Invalid, UnicodeError) as error:
            raise Invalid(f"{path}: {error}") from None
    fallback_titles = {}
    for path, obj in dubmods.items():
        try:
            folder = validate_dubmod(path, obj, titles)
            if path.split("/")[2] == EXAMPLES:
                continue
            if "title" in obj:
                identity = fallback_titles.setdefault(folder, obj["title"])
                require(identity == obj["title"], "inconsistent title metadata within dubmod folder")
            add(path, f"dubmod:{folder}:{obj['id']}", "dubmod", 1, [])
        except Invalid as error:
            raise Invalid(f"{path}: {error}") from None
    game_dependencies(games)
    graph_check(records)
    for identifier, (path, obj) in evidence.items():
        claims = obj.get("claims")
        require(identifier in titles and titles[identifier].get("evidence_index") == "evidence-index.json"
                and obj.get("schema") == EVIDENCE and obj.get("title_id") == identifier
                and isinstance(claims, list) and claims, f"{path}: invalid or unbound evidence index")
        claim_ids = set()
        for claim in claims:
            require(isinstance(claim, dict) and all(isinstance(claim.get(key), str) and claim[key]
                    for key in ("id", "kind"))
                    and claim["id"] not in claim_ids, f"{path}: invalid or duplicate claim")
            claim_ids.add(claim["id"])
        require(set(claim_references(titles[identifier])) == claim_ids,
                f"{path}: title claim references differ from the evidence index")
        add(path, f"evidence:{identifier}", "evidence", titles[identifier]["profile_version"],
            [f"title:{identifier}"])
    for path, title in models.items():
        obj = titles.get(title, {})
        model = obj.get("model")
        card = f"models/{title}/MODEL-CARD.md"
        checkpoint = PurePosixPath(path).stem
        require(isinstance(model, dict) and model.get("path") == path and model.get("card") == card
                and card in files and digest(files[path]).encode() in files[card],
                f"{path}: model binding or model card checksum mismatch")
        add(path, f"model:{checkpoint}", "model", obj["profile_version"], [f"title:{title}"])
    for key, obj in titles.items():
        require("evidence_index" not in obj or key in evidence, f"{key}: evidence index missing")
        require("model" not in obj or (isinstance(obj["model"], dict)
                and isinstance(obj["model"].get("path"), str)
                and models.get(obj["model"]["path"]) == key), f"{key}: model missing")
    for path in files:
        if path.startswith("bibles/"):
            require(path.split("/")[1] in layers, f"{path}: missing Bible franchise root")
        if path.startswith("models/") and path.endswith(".md"):
            require(path.split("/")[1] in models.values(), f"{path}: orphan model card")
    return {"schema": "said.profiles.index.v2", "profiles": [records[key] for key in sorted(records)],
            "bible_original_languages": bible_languages, "bible_franchises": bible_franchises}


def compact_games(profiles, selected):
    """Resolve the candidate graph and compact selected profiles against their parents."""
    game_dependencies(profiles)
    inherited, reduced, counts = {}, {}, {}

    def resolve(identifier):
        if identifier in inherited:
            return inherited[identifier]
        obj = profiles[identifier]
        base = {}
        for parent in obj.get("inherits", []):
            base = overlay(base, resolve(parent))
        if identifier in selected:
            obj, counts[identifier] = game_data(obj, base)
            reduced[identifier] = obj
        inherited[identifier] = overlay(base, obj)
        return inherited[identifier]

    for identifier in selected:
        resolve(identifier)
    return reduced, counts


def manifests(files, patterns, allowed=None):
    catalog = make_catalog(files, patterns, allowed)
    index = blob(catalog)
    payloads = {**files, "index.json": index}
    checksums = "".join(f"{digest(payloads[path])}  {path}\n" for path in sorted(payloads)).encode()
    check_private("index.json", index, patterns, catalog, allowed)
    check_private("SHA256SUMS", checksums, patterns, allowed=allowed)
    return {"index.json": index, "SHA256SUMS": checksums}, catalog


def verify(files, patterns, allowed=None):
    payloads = {key: data for key, data in files.items() if key not in GENERATED}
    expected, catalog = manifests(payloads, patterns, allowed)
    for path, data in expected.items():
        require(path in files, f"missing {path}")
        check_private(path, files[path], patterns, json_object(files[path]) if path.endswith(".json") else None,
                      allowed)
        require(files[path] == data, f"stale or invalid {path}")
    return catalog


@contextmanager
def writer_lock(root):
    lock = root / ".profile-write-lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise Invalid("another writer holds the repository lock") from None
    try:
        yield
    finally:
        lock.rmdir()


def write_changes(root, updates, previous):
    """Replace each changed file atomically and restore originals on write failure."""
    applied = []
    try:
        for path, data in updates.items():
            if previous.get(path) == data:
                continue
            _atomic_file(root / path, data)
            applied.append(path)
    except OSError:
        for path in reversed(applied):
            if path in previous:
                _atomic_file(root / path, previous[path])
            else:
                (root / path).unlink()
        raise


def _atomic_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
        except BaseException:
            handle.close()
            temporary.unlink()
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
