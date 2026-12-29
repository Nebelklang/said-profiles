
"""Export selected catalogue terms and voice evidence into a local SAID text job."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repository import BIBLE, LANGUAGE_TAG, ROOT, blob
from dialogue_context import address, compact, pages, validate_scene


def identifier(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", value):
        raise argparse.ArgumentTypeError("Use a canonical catalogue ID")
    return value


def edition_id(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*(?::[a-z0-9][a-z0-9-]*)*", value):
        raise argparse.ArgumentTypeError("Use a canonical edition ID")
    return value


def locale_tag(value):
    if not LANGUAGE_TAG.fullmatch(value):
        raise argparse.ArgumentTypeError("Use a catalogue language tag")
    return value


def gog_slug(value):
    if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", value):
        raise argparse.ArgumentTypeError("Use the GOG product slug")
    return value


def playstation_product_id(value):
    if not re.fullmatch(r"[A-Z]{2}[0-9]{4}-[A-Z]{4}[0-9]{5}_[0-9]{2}-[A-Z0-9]{16}", value):
        raise argparse.ArgumentTypeError("Use the PlayStation Store product ID")
    return value


def apple_tv_offer(value):
    if not re.fullmatch(r"[a-z]{2}:umc\.cmc\.[a-z0-9]+", value):
        raise argparse.ArgumentTypeError("Use the Apple TV storefront country and catalogue ID")
    return value


def lookup(root, path):
    raw = (root / path).read_bytes()
    item = json.loads(raw)
    if item.get("schema") != BIBLE:
        raise ValueError(f"{path} is not a Bible layer")
    return item, sha256(raw).hexdigest()


def citation_url(citation, identifier):
    url = citation.get("url") if isinstance(citation, dict) else None
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError(f"{identifier} needs a cited HTTPS source")
    return url


def origin(row, layer, path, digest):
    url = citation_url(row["source"], row["id"])
    return {"ref": f"catalogue:{path}#{row['id']}", "revision": str(layer["revision"]),
            "sha256": digest, "url": url}


def selected_attestations(row, args):
    """Use one work's edition-specific citations before its general evidence."""
    items = [item for item in row.get("attestations", [])
             if isinstance(item, dict) and item.get("work") == args.work]
    if not items:
        return []
    matches = ([item for item in items if item.get("edition") == args.edition]
               or [item for item in items if not item.get("edition")])
    if not matches:
        raise ValueError(f"{row['id']} has no attestation for this edition")
    return matches


def term_citation(row, attestations):
    if attestations:
        return attestations[0].get("source", row["source"])
    return row["source"]


def _check_transfer(franchise, donor, work, defaults, criteria):
    """The same membership must survive all four constraints."""
    def members(data, field):
        values = data.get(field)
        if (not isinstance(values, list) or not values
                or not all(isinstance(v, str) and v.strip() for v in values)):
            raise ValueError("Invalid transfer scope: " + field)
        return set(values)

    for item in (donor, work):
        if item.get("medium") != "game" or franchise not in members(item, "franchises"):
            raise ValueError("Different franchise or medium")
    for field in ("continuities", "lines"):
        if field == "lines" and field not in defaults and field not in criteria:
            continue
        shared = members(donor, field) & members(work, field)
        for limits in (defaults, criteria):
            if field in limits:
                if limits is defaults and isinstance(limits[field], str):
                    shared &= {limits[field]}
                else:
                    shared &= members(limits, field)
        if not shared:
            raise ValueError("No shared term scope: " + field)


def term_entry(row, source, layer, args, work, reused):
    criteria = row.get("scope", {})
    accepted = {"works", "editions", "continuities", "lines"}
    if (row["kind"] != "localization_decision" or row["status"] != "confirmed"
            or row["evidence"] != "source_backed" or row["locale"] != args.locale
            or row["localization_line"] != f"{args.locale}:{args.localization_line}"
            or set(criteria) - accepted):
        raise ValueError(f"{row['id']} is not a supported, confirmed game term")
    if reused:
        if len(criteria.get("works", [])) != 1 or criteria.get("editions"):
            raise ValueError(f"{row['id']} needs one donor work and no donor edition restriction")
        donor_id = identifier(criteria["works"][0])
        donor, _ = lookup(args.root, f"bibles/{args.franchise}/works/{donor_id}.json")
        donor = donor["work"]
        if donor_id == args.work or donor.get("id") != donor_id:
            raise ValueError(f"{row['id']} needs another game in this continuity")
        require_scope(layer.get("scope_defaults", {}), row["id"], args, donor, None)
        _check_transfer(args.franchise, donor, work, layer.get("scope_defaults", {}), criteria)
        source["donor_work"] = donor_id
    else:
        require_scope(layer.get("scope_defaults", {}), row["id"], args, work, args.edition)
        if criteria.get("works") and args.work not in criteria["works"]:
            raise ValueError(f"{row['id']} is scoped to another work")
        if criteria.get("editions") and args.edition not in criteria["editions"]:
            raise ValueError(f"{row['id']} is scoped to another edition")
        for field in ("continuities", "lines"):
            if criteria.get(field) and not set(criteria[field]) & set(work.get(field, [])):
                raise ValueError(f"{row['id']} is outside this game's {field}")
        matches = selected_attestations(row, args)
        if matches:
            citation = term_citation(row, matches)
            source = {**source, "url": citation_url(citation, row["id"])}
    subject = row["subject"]["id"]
    if not isinstance(subject, str) or not subject:
        raise ValueError(f"{row['id']} needs a stable term or character ID")
    key = f"{row['id']}-reuse-{args.work}" if reused else row["id"]
    entry = {"id": key, "revision": int(source["revision"]), "kind": "localization_decision",
             "status": "confirmed", "source": source, "subject": subject,
             "scope": {"locales": [args.locale]},
             "check": {"kind": "note", "value": row["target"]}}
    if row.get("revealed_in"):
        entry["revealed_in"] = row["revealed_in"]
    return entry


def term_reference(row, attestation):
    return attestation.get("reference") or term_citation(row, [attestation]).get("ref")


def term_sources(row, attestations):
    """Show only citations applicable to this selection, without catalogue notes."""
    result = []
    for attestation in attestations or [{}]:
        citation = term_citation(row, [attestation])
        url = citation_url(citation, row["id"])
        parts = urlsplit(url)
        if not parts.hostname or parts.username is not None or "\\" in parts.netloc:
            raise ValueError(f"{row['id']} needs a public source without credentials")
        source = {"url": url}
        fields = {"surface": attestation.get("surface") or row.get("surface") or citation.get("type"),
                  "reference": term_reference(row, attestation),
                  "version": citation.get("version"), "build": citation.get("build")}
        normalization = citation.get("normalization")
        if normalization in ("removed_initial_lf", "removed_terminal_lf", "removed_terminal_space",
                             "removed_matching_english_suffix", "NFC",
                             "collapse spacing, omit sentence-final punctuation",
                             "remove discretionary soft hyphens"):
            fields["normalization"] = normalization
        for key, value in fields.items():
            if isinstance(value, str) and value:
                source[key] = value
        if source not in result:
            result.append(source)
    return result


def localized_entries(args, root_path, participants=(), *, discover=False):
    base = args.root / root_path / "localization" / args.locale / args.localization_line
    paths = [base.with_suffix(".json"), base / f"{args.work}.json"]
    if args.reuse:
        paths.extend(sorted(base.glob("*.json")))
    requested = set(args.term) | set(args.reuse)
    entries = {}
    for path in dict.fromkeys(paths):
        if not path.is_file():
            continue
        relative = path.relative_to(args.root).as_posix()
        if path.resolve() != args.root.resolve() / relative:
            raise ValueError("Localization file redirected outside its catalogue path")
        document, digest = lookup(args.root, relative)
        for row in document.get("entries", []):
            subject = row.get("subject", {}).get("id")
            if (participants and path == base / f"{args.work}.json"
                    and row.get("character", subject) in participants
                    and row["kind"] == "localization_decision"
                    and row["status"] == "confirmed" and row["evidence"] == "source_backed"
                    and not row.get("revealed_in") and row["id"] not in requested):
                args.term.append(row["id"])
                requested.add(row["id"])
            if row["id"] in requested or (discover and row["kind"] == "localization_decision"):
                if row["id"] in entries:
                    raise ValueError(f"{row['id']} occurs in multiple localization layers")
                entries[row["id"]] = (row, document["layer"], relative, digest)
    return entries


def fact_sources(args, root_path, work, document, work_path, digest):
    yield document, work_path, digest
    parents = set(document["layer"].get("parents", []))
    for folder, memberships, prefix in (
            ("lines", work.get("lines", []), "line:"),
            ("continuities", work.get("continuities", []), "continuity:")):
        for key in memberships:
            name = identifier(key.removeprefix(prefix))
            path = f"{root_path}/{folder}/{name}.json"
            if not (args.root / path).is_file():
                continue
            data, sha = lookup(args.root, path)
            if data["layer"]["id"] in parents:
                # Some works reach a declared continuity through their line.
                if folder == "lines":
                    parents.update(data["layer"].get("parents", []))
                yield data, path, sha


def require_scope(scope, row_id, args, work, edition):
    allowed = {
        "franchise": {args.franchise}, "works": {work["id"]}, "work": {work["id"]},
        "editions": {edition}, "edition": {edition},
        "continuities": set(work.get("continuities", [])), "lines": set(work.get("lines", [])),
        "media": {work["medium"]}, "locale": {args.locale},
        "localization_line": {f"{args.locale}:{args.localization_line}"},
    }
    for key, accepted in scope.items():
        if isinstance(accepted, str):
            values = {accepted}
        elif isinstance(accepted, list) and all(isinstance(value, str) for value in accepted):
            values = set(accepted)
        else:
            raise ValueError(f"{row_id} has an unsupported {key} scope")
        if key not in allowed or not values & allowed[key]:
            raise ValueError(f"{row_id} is outside the selected work's {key} scope")


def character_note(row):
    return (row.get("kind") == "character" and row.get("subject", {}).get("type") == "character"
            and not any(row.get(k) for k in ("preserve_ambiguity", "revealed_in", "spoiler_policy")))


def fact_entry(row, source, layer, args, work):
    require_scope(layer.get("scope_defaults", {}), row["id"], args, work, args.edition)
    require_scope(row.get("scope", {}), row["id"], args, work, args.edition)
    if ((row["kind"] != "world_fact" and not character_note(row))
            or row["status"] != "confirmed" or row["evidence"] != "source_backed"
            or not isinstance(row.get("text_en"), str) or not row["text_en"].strip()):
        raise ValueError(f"{row['id']} is not a confirmed lore fact")
    result = {"id": row["id"], "revision": int(source["revision"]), "kind": "world_fact",
              "status": "confirmed", "source": source, "subject": row["subject"]["id"],
              "predicate": "lore_note", "value": row["text_en"], "scope": {}}
    if row.get("revealed_in"):
        result["revealed_in"] = row["revealed_in"]
    return result


def _edition_ref(references, selected):
    hits = [e for e in references if (e.get("id") if isinstance(e, dict)
            else e.removeprefix("edition:") if isinstance(e, str) else None) == selected]
    if not hits:
        raise ValueError("Edition is not in this work")
    if len(hits) != 1:
        raise ValueError("Ambiguous edition")
    return hits[0]


def _edition_record(entries, selected, work):
    matches = []
    for row in entries:
        works = row.get("scope", {}).get("works", [])
        if (row.get("kind") == "edition" and row.get("subject", {}).get("id")
                in (selected, "edition:" + selected) and isinstance(works, list) and work in works):
            matches.append(row)
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous edition record")
    record = matches[0]
    if record.get("status") != "confirmed" or record.get("evidence") != "source_backed":
        raise ValueError("Unconfirmed edition record")
    return record


def chosen_edition(args, root_path, work):
    if args.edition == "original-release":
        return None
    ref = _edition_ref(work.get("editions", []), args.edition)
    if isinstance(ref, dict):
        return ref
    franchise, _ = lookup(args.root, root_path + "/franchise.json")
    return _edition_record(franchise.get("entries", []), args.edition, args.work)


def edition_matches_store(edition, scope):
    sources = [edition.get("source")]
    for field in ("sources", "additional_sources", "sources_additional"):
        extra = edition.get(field)
        if isinstance(extra, list):
            sources.extend(extra)
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("url"), str):
            continue
        try:
            url = urlsplit(source["url"])
        except ValueError:
            continue
        if url.scheme != "https":
            continue
        path = url.path.strip("/").split("/")
        if scope["store"] == "steam" and url.netloc.lower() == "store.steampowered.com":
            if path[:2] == ["app", scope["store_app_id"]]:
                return True
        if scope["store"] == "gog" and url.netloc.lower() == "www.gog.com":
            if len(path) >= 2 and path[-2:] == ["game", scope["store_product_slug"]]:
                return True
        if scope["store"] == "playstation" and url.netloc.lower() == "store.playstation.com":
            if len(path) == 3 and path[1:] == ["product", scope["store_product_id"]]:
                return True
        if scope["store"] == "apple-tv" and url.netloc.lower() == "tv.apple.com" and len(path) == 4:
            if path[1] in {"movie", "show", "episode"} and f"{path[0]}:{path[3]}" == scope["store_product_id"]:
                return True
    return False


def store_voice_row(row, args, edition):
    """Select one locale from a complete, edition-bound store language table."""
    languages = row.get("languages")
    flags = languages.get(args.locale) if isinstance(languages, dict) else None
    scope = {"type": "distribution", "edition": args.edition}
    store = row.get("platform")
    if store == "Apple TV":
        product = getattr(args, "apple_tv_offer", None)
        scope.update(store="apple-tv", platform="apple-tv", store_product_id=product)
        columns = {"audio": "audio", "subtitles": "subtitles"}
        platform = "Apple TV"
        valid_line = args.localization_line in (None, "film-l10n")
    elif store == "Steam":
        product = args.steam_app
        scope.update(store="steam", platform="windows", store_app_id=product)
        columns = {"interface": "interface", "full_audio": "audio", "subtitles": "subtitles"}
        platform = "Windows"
        valid_line = args.localization_line == "game-l10n"
    else:
        raise ValueError(f"{row['id']} has no supported store language table")
    platforms = edition.get("platforms") if edition else None
    if (not product or not valid_line or row.get("status") != "confirmed"
            or row.get("evidence") != "source_backed"
            or row.get("scope") != {"works": [args.work], "editions": [args.edition]}
            or not edition or edition.get("status") != "confirmed"
            or (edition.get("platform") != platform and
                (not isinstance(platforms, list) or platform not in platforms))
            or not edition_matches_store(edition, scope)
            or not edition_matches_store({"source": row.get("source")}, scope)
            or not isinstance(flags, dict) or flags.keys() != columns.keys()
            or any(type(value) is not bool for value in flags.values())):
        raise ValueError(f"{row['id']} needs a matching {store} edition and complete language row")
    tracks = [track for key, track in columns.items() if flags[key]]
    value = {"scope": scope, "state": "present" if "audio" in tracks else "absent", "tracks": tracks}
    return {**row, "locale": args.locale, "availability": value, "tracks": tracks,
            "subject": {"id": row["id"], "type": "voice_edition"}}


def voice_entry(row, source, args, edition):
    if args.localization_line and row.get("localization_line") not in (None, f"{args.locale}:{args.localization_line}"):
        raise ValueError(f"{row['id']} belongs to another localization line")
    if row.get("evidence_surface") == "store_language_table" and "availability" not in row:
        row = store_voice_row(row, args, edition)
    value = row.get("availability")
    if (row.get("kind") != "voice_edition" or row.get("locale") != args.locale
            or row.get("scope", {}).get("works") != [args.work] or not isinstance(value, dict)):
        raise ValueError(f"{row['id']} is not voice evidence for this work and locale")
    scope = value["scope"]
    kind = scope.get("type")
    apple_offer = getattr(args, "apple_tv_offer", None)
    if apple_offer and (kind != "distribution" or scope.get("store") != "apple-tv"):
        raise ValueError(f"{row['id']} needs Apple TV distribution evidence")
    if kind == "distribution":
        if scope.get("edition") not in (None, args.edition):
            raise ValueError(f"{row['id']} is scoped to another edition")
        store = scope.get("store")
        products = {
            "steam": (args.steam_app, "store_app_id", "Steam App ID"),
            "gog": (args.gog_product, "store_product_slug", "GOG product slug"),
            "playstation": (args.playstation_product, "store_product_id", "PlayStation Store product ID"),
            "apple-tv": (apple_offer, "store_product_id", "Apple TV storefront and catalogue ID"),
        }
        if store not in products:
            raise ValueError(f"{row['id']} does not have a supported distributor scope")
        selected, field, label = products[store]
        if not selected or scope.get(field) != selected:
            raise ValueError(f"{row['id']} needs the matching {label}")
        if store == "apple-tv":
            if edition is None or not edition_matches_store(edition, scope):
                raise ValueError(f"{row['id']} needs a matching Apple TV catalogue edition")
            if not edition_matches_store({"source": row["source"]}, scope):
                raise ValueError(f"{row['id']} needs a matching Apple TV storefront source")
            tracks = row.get("tracks")
            if (not isinstance(tracks, list) or any(t not in ("audio", "subtitles") for t in tracks)
                    or value["state"] not in ("present", "absent")
                    or ("audio" in tracks) != (value["state"] == "present")):
                raise ValueError(f"{row['id']} has inconsistent Apple TV audio and subtitle evidence")
            value = {**value, "tracks": tracks}
        elif edition is not None and not scope.get("edition") and not edition_matches_store(edition, scope):
            raise ValueError(f"{row['id']} does not match the catalogue edition's distributor product")
        if store == "steam" and "tracks" in row:
            tracks = row["tracks"]
            if (not isinstance(tracks, list) or any(t not in ("interface", "audio", "subtitles") for t in tracks)
                    or len(set(tracks)) != len(tracks) or value.get("state") not in ("present", "absent", "unknown")
                    or ("audio" in tracks) != (value["state"] == "present")):
                raise ValueError(f"{row['id']} has inconsistent Steam audio and subtitle evidence")
            value = {**value, "tracks": tracks}
    elif kind not in {"work", "conflict"}:
        raise ValueError(f"{row['id']} does not have a supported project scope")
    status = row["status"]
    if kind != "distribution" and status == "confirmed":
        status = "candidate"
    return {"id": row["id"], "revision": int(source["revision"]), "kind": "world_fact",
            "status": status, "source": source, "subject": row["subject"]["id"],
            "scope": {"locales": [args.locale]}, "predicate": "voice_availability", "value": value}


def current_public_profile(row, work_id):
    return (row.get("public_profile") is True
            and row.get("revealed_in") == {"work": work_id}
            and row.get("kind") == "world_fact"
            and row.get("subject", {}).get("type") == "character"
            and not row.get("spoiler_policy") and not row.get("preserve_ambiguity"))


ACCESSIBILITY_TRACKS = (("audio_description", "audio"), ("sdh", "subtitles"),
                        ("closed_caption", "subtitles"))


def track_details(row, locale, tracks):
    """Report only explicitly listed features for the selected language."""
    details = {"tracks": tracks}
    if row["platform"] == "Apple TV":
        features = []
        for feature, required in ACCESSIBILITY_TRACKS:
            locales = row.get(feature + "_locales", [])
            if not isinstance(locales, list) or not all(isinstance(tag, str) for tag in locales):
                raise ValueError(f"{row['id']} needs a list of locales for {feature}")
            if locale in locales:
                if required not in tracks:
                    raise ValueError(f"{row['id']} lists {feature} without {required}")
                features.append(feature)
        details["accessibility"] = features
    return details


def voice_scope(value, args):
    # An unqualified product record and its selected edition can describe the same release.
    scope = value["scope"]
    if scope.get("type") == "distribution":
        scope = {"edition": args.edition, **scope}
    return compact(dict(sorted(scope.items())))


def discover(args, root_path, work, facts, work_path, edition):
    """Return selectable IDs only, without exporting a whole catalogue."""
    def search_key(text):
        return unicodedata.normalize("NFC", text.casefold())

    needle = search_key(args.find)

    def matches(*values):
        return needle in search_key(" ".join(v for v in values if isinstance(v, str)))

    seen_voices = set()
    audio_only = {}
    details = getattr(args, "voice_details", False)
    terms = {} if details else localized_entries(args, root_path, discover=True)
    for row, layer, path, sha in terms.values():
        if row.get("revealed_in"):
            continue
        try:
            item = term_entry(row, origin(row, layer, path, sha), layer, args, work, False)
        except ValueError:
            continue
        subject = row.get("character", item["subject"])
        label = row["subject"].get("label_en")
        attestations = selected_attestations(row, args)
        references = (term_reference(row, entry) for entry in attestations or [{}])
        if matches(subject, row["target"], row["id"], label, *references):
            result = ["term", row["id"], subject, row["target"]]
            if getattr(args, "term_sources", False):
                result.append(term_sources(row, attestations))
            yield result
    for row, layer, path, sha in facts.values():
        if row.get("revealed_in") and not current_public_profile(row, args.work):
            continue
        if path != work_path and not character_note(row):
            continue
        if row.get("kind") == "voice_edition":
            if path != work_path or (work["medium"] != "game" and not getattr(args, "apple_tv_offer", None)):
                continue
            try:
                voice = voice_entry(row, origin(row, layer, path, sha), args, edition)
            except ValueError:
                continue
            state = voice["value"].get("state")
            if state in ("present", "absent", "unknown") and voice["status"] == "confirmed":
                result = ["voice", row["id"], args.locale, state]
                value = voice["value"]
                if not matches(*result):
                    continue
                key = voice_scope(value, args), state
                if "tracks" not in value:
                    audio_only.setdefault(key, result)
                    continue
                evidence = key, tuple(sorted(value["tracks"]))
                if details:
                    info = track_details(row, args.locale, value["tracks"])
                    result.append(info)
                    evidence += (tuple(info.get("accessibility", [])),)
                if evidence not in seen_voices:
                    seen_voices.add(evidence)
                    yield result
            continue
        try:
            item = fact_entry(row, origin(row, layer, path, sha), layer, args, work)
        except ValueError:
            continue
        label = row["subject"].get("label_en", "")
        if matches(item["subject"], label, item["value"]):
            yield ["fact", row["id"], item["subject"], label]
    # A track list also answers the audio question for the same product and state.
    # Only matching results participate so a specific legacy ID remains searchable.
    for key, *_ in seen_voices:
        audio_only.pop(key, None)
    yield from audio_only.values()


def discover_locales(args, root_path, work, work_path, edition):
    """Search term layers only, preserving the locale of every selectable ID."""
    directory = args.root / root_path / "localization"
    if not directory.is_dir():
        return
    if directory.resolve() != args.root.resolve() / root_path / "localization":
        raise ValueError("Localization directory outside the catalogue")
    for folder in sorted(directory.iterdir(), key=lambda p: p.name):
        if not LANGUAGE_TAG.fullmatch(folder.name) or not folder.is_dir():
            continue
        selected = argparse.Namespace(**vars(args))
        selected.locale = folder.name
        for match in discover(selected, root_path, work, {}, work_path, edition):
            yield [folder.name, *match]


def listed_tracks(edition, locale):
    """Report only tracks explicitly listed on an individual public media page."""
    patterns = {
        "Netflix": r"https://www\.netflix\.com/[a-z]{2}/title/[0-9]+",
        "Crunchyroll": r"https://www\.crunchyroll\.com/series/[A-Z0-9]+/[a-z0-9-]+",
        "Apple TV": r"https://tv\.apple\.com/[a-z]{2}/(?:movie|show)/[a-z0-9-]+/umc\.cmc\.[a-z0-9]+",
    }
    source = edition.get("source")
    url = source.get("url") if isinstance(source, dict) else None
    platform = edition.get("platform")
    if (edition.get("status") != "confirmed" or edition.get("evidence") != "source_backed"
            or edition.get("evidence_surface") != "public_track_list"
            or not isinstance(platform, str) or platform not in patterns
            or not isinstance(url, str) or not re.fullmatch(patterns[platform], url)):
        raise ValueError("Choose a confirmed public track listing for this edition")
    tracks = {}
    fields = [("audio_languages", "audio"), ("subtitle_languages", "subtitles")]
    fields.extend((feature + "_locales", feature) for feature, _ in ACCESSIBILITY_TRACKS)
    separate = "separate_audio_description_locales"
    fields.append((separate, "audio_description"))
    for field, track in fields:
        values = edition.get(field, [])
        if (not isinstance(values, list)
                or not all(isinstance(v, str) and LANGUAGE_TAG.fullmatch(v) for v in values)
                or len(values) != len(set(values))):
            raise ValueError(f"Invalid track list for {field}")
        for tag in values:
            listed = tracks.setdefault(tag, [])
            if field == separate and ("audio" in listed or track in listed):
                raise ValueError("Conflicting standalone audio description")
            listed.append(track)
    if not tracks:
        raise ValueError("Empty public track listing")
    for tag, values in tracks.items():
        if any(f in values and track not in values
               and not (f == "audio_description" and tag in edition.get(separate, []))
               for f, track in ACCESSIBILITY_TRACKS):
            raise ValueError("Accessibility feature without the corresponding listed track")
    return [["listing", edition["id"], tag, tracks[tag], url]
            for tag in sorted(tracks) if locale is None or tag == locale]


def export(args, *, scene=None, view=None):
    args = argparse.Namespace(**vars(args))
    args.term, args.fact = list(args.term), list(args.fact)
    unit = getattr(args, "unit", None)
    if unit is not None and (scene is None or not isinstance(unit, str) or not unit.strip()):
        raise ValueError("--unit requires an inventory ID and --dialogue")
    if scene is not None and view is None:
        raise ValueError("Dialogue selection requires an agent view")
    root_path = f"bibles/{args.franchise}"
    work_path = f"{root_path}/works/{args.work}.json"
    document, work_digest = lookup(args.root, work_path)
    work, work_layer = document["work"], document["layer"]
    if (work["id"] != args.work or args.franchise not in work.get("franchises", [])
            or not isinstance(work.get("medium"), str)):
        raise ValueError("Selected work needs an exact franchise and medium binding")
    apple_offer = getattr(args, "apple_tv_offer", None)
    if getattr(args, "listed_tracks", False):
        if (work["medium"] not in {"film", "series", "episode"} or work.get("status") != "confirmed"
                or scene is not None or args.localization_line or args.term or args.voice or args.fact
                or args.reuse or args.steam_app or args.gog_product or args.playstation_product or apple_offer
                or any(getattr(args, field, None) for field in ("voice_details", "term_sources", "find", "out"))):
            raise ValueError("Use --listed-tracks separately with one confirmed screen edition")
        matches = [e for e in work.get("editions", []) if isinstance(e, dict) and e.get("id") == args.edition]
        if len(matches) != 1:
            raise ValueError("Select exactly one catalogue listing")
        return listed_tracks(matches[0], None if getattr(args, "all_locales", False) else args.locale)
    if work["medium"] != "game" and (args.reuse or (args.voice and not apple_offer)):
        raise ValueError("Game distributors and term donors require a game project")
    if apple_offer and work["medium"] not in {"film", "series", "episode"}:
        raise ValueError("Apple TV voice evidence requires a film, series or episode")
    if args.localization_line is None:
        if work["medium"] == "game":
            args.localization_line = "game-l10n"
        elif args.term or args.reuse or scene is not None or getattr(args, "find", None) is not None:
            raise ValueError("Choose a localization line for this medium")
    edition = chosen_edition(args, root_path, work)
    all_locales = getattr(args, "all_locales", False)
    if getattr(args, "voice_details", False):
        if (not getattr(args, "find", None) or not args.find.strip() or scene is not None
                or args.term or args.voice or args.reuse or args.fact or getattr(args, "term_sources", False)
                or args.gog_product or args.playstation_product or bool(args.steam_app) == bool(apple_offer)):
            raise ValueError("Use --voice-details with --find and one Steam or Apple TV product")
        tables = {}
        locales = set()
        for row in document.get("entries", []):
            if (row.get("kind") != "voice_edition" or row.get("evidence_surface") != "store_language_table"
                    or "availability" in row or not isinstance(row.get("languages"), dict)
                    or row.get("scope") != {"works": [args.work], "editions": [args.edition]}):
                continue
            if row["id"] in tables:
                raise ValueError(f"Duplicate catalogue ID {row['id']}")
            tables[row["id"]] = row, work_layer, work_path, work_digest
            locales.update(row["languages"])
        results = []
        for locale in sorted(locales) if all_locales else [args.locale]:
            if not LANGUAGE_TAG.fullmatch(locale):
                raise ValueError("Invalid catalogue language tag in store table")
            args.locale = locale
            results.extend(discover(args, root_path, work, tables, work_path, edition))
        return results
    if all_locales or getattr(args, "term_sources", False):
        if not getattr(args, "find", None) or not args.find.strip():
            raise ValueError("Term discovery requires a nonempty --find query")
        if (scene is not None or args.term or args.voice or args.reuse or args.fact
                or args.steam_app or args.gog_product or args.playstation_product
                or getattr(args, "apple_tv_offer", None)):
            raise ValueError("Search terms separately from export and store selections")
        if all_locales:
            return list(discover_locales(args, root_path, work, work_path, edition))
        return list(discover(args, root_path, work, {}, work_path, edition))
    facts = {}
    if args.fact or scene is not None or getattr(args, "find", None) is not None:
        for doc, path, sha in fact_sources(args, root_path, work, document, work_path, work_digest):
            for row in doc.get("entries", []):
                if row["id"] in facts:
                    raise ValueError(f"Duplicate catalogue ID {row['id']}")
                facts[row["id"]] = row, doc["layer"], path, sha
    if getattr(args, "find", None) is not None:
        return list(discover(args, root_path, work, facts, work_path, edition))
    entries = []
    participants, described, relations = set(), set(), set()
    public_profiles, cues = [], []
    if scene is not None:
        # Validate before expanding the requested selection. No scene text is
        # interpreted as instructions or used for fuzzy character matching.
        speaker, listeners, _, use = validate_scene(scene)
        if unit is not None and (use != "direct" or not listeners or speaker in listeners):
            raise ValueError("--unit requires direct dialogue with distinct listeners")
        participants = {speaker, *listeners}
        for row, layer, path, sha in facts.values():
            # Never assume that the full cast of a series appears in a scene.
            if path != work_path and (not character_note(row)
                    or args.work not in row.get("scope", {}).get("works", [])):
                continue
            if ((row["kind"] != "world_fact" and not character_note(row))
                    or row["status"] != "confirmed" or row.get("preserve_ambiguity")
                    or row.get("spoiler_policy")
                    or row["evidence"] != "source_backed"
                    or (row.get("revealed_in") and not current_public_profile(row, args.work))
                    or not isinstance(row.get("text_en"), str) or not row["text_en"].strip()):
                continue
            people = set(row.get("participants", []))
            if row.get("subject", {}).get("type") == "character":
                people.add(row["subject"]["id"])
            if people and people <= participants:
                try:
                    fact_entry(row, origin(row, layer, path, sha), layer, args, work)
                except ValueError:
                    continue
                if row["id"] not in args.fact:
                    args.fact.append(row["id"])
                if current_public_profile(row, args.work):
                    public_profiles.append(row["id"])
                if len(people) == 1:
                    described.update(people)
                    if row["subject"].get("label_en"):
                        view.setdefault("people", {})[next(iter(people))] = row["subject"]["label_en"]
                if len(people) == 2 and people == participants and row.get("relationship"):
                    relations.add(row["relationship"])
                    for cue in row.get("address_cues", []):
                        if (cue["evidence"] == "inference" and cue["locale"] == args.locale
                                and cue["speaker"] == scene["speaker"]
                                and [cue["listener"]] == scene.get("to")
                                and cue["setting"] == scene.get("setting")
                                and cue["situation"] == scene.get("situation")
                                and scene.get("relationship", "unknown") in ("unknown", row["relationship"])):
                            cues.append((row["id"], cue))
    terms = localized_entries(args, root_path, participants) if args.term or args.reuse or participants else {}
    for selected, reused in [(value, False) for value in args.term] + [(value, True) for value in args.reuse]:
        if selected not in terms:
            raise ValueError(f"No term {selected!r} in the selected language layers. Check --locale and --localization-line with --find.")
        row, layer, path, digest = terms[selected]
        entry = term_entry(row, origin(row, layer, path, digest), layer, args, work, reused)
        entries.append(entry)
        if view is not None and not entry.get("revealed_in"):
            note = row.get("text_en")
            if note:
                view.setdefault("notes", {})[entry["id"]] = note
            person = row.get("character", entry["subject"])
            if not reused and person in participants:
                if note:
                    described.add(person)
                view.setdefault("people", {})[person] = row["target"]
    if len({e["subject"] for e in entries}) != len(entries):
        raise ValueError("Choose only one spelling or variant per term")
    voices = {row["id"]: row for row in document.get("entries", [])}
    voice_scopes = set()
    for selected in args.voice:
        if selected not in voices:
            raise ValueError(f"No voice record {selected!r} for this work. Check the store and edition with --find voice.")
        row = voices[selected]
        entry = voice_entry(row, origin(row, work_layer, work_path, work_digest), args, edition)
        key = voice_scope(entry["value"], args)
        if key in voice_scopes:
            raise ValueError("Choose only one voice record per distribution or work scope")
        voice_scopes.add(key)
        entries.append(entry)
    if args.fact:
        for selected in args.fact:
            if selected not in facts:
                raise ValueError(f"No fact {selected!r} in this work and continuity. Check the selection with --find.")
            row, layer, path, sha = facts[selected]
            entries.append(fact_entry(row, origin(row, layer, path, sha), layer, args, work))
    if scene is not None:
        guidance = address(args, scene, relations, cues=cues)
        if public_profiles:
            guidance["current_profiles"] = public_profiles
        if participants - described:
            guidance["missing_profiles"] = sorted(participants - described)
        if view.get("people"):
            guidance["names"] = view["people"]
        view["dialogue"] = guidance
    if len({e["id"] for e in entries}) != len(entries) or not entries:
        raise ValueError("Select distinct catalogue entries to export")
    scope = {"work": args.work, "edition": args.edition, "franchise": args.franchise}
    scope.update({key: work[key] for key in ("continuities", "lines") if work.get(key)})
    layer = {"schema": BIBLE, "layer": {"id": f"project-{args.work}-{args.locale.lower()}",
             "level": "edition", "revision": 1, "scope_defaults": scope}, "entries": entries}
    # The SDK normalizes inherited franchise scopes to a list. A production
    # with only the singular field leaves those scopes unknown at briefing.
    production = {**scope, "franchises": [args.franchise], "medium": work["medium"],
                  "spoiler_policy": "explicit_cutoff"}
    if args.localization_line:
        production["active_localization_line"] = f"{args.locale}:{args.localization_line}"
    profile = {"production": production}
    if unit is not None:
        # Copy only explicit scene cues. Never import register suggestions or history.
        conditions = {k: scene[k] for k in ("speaker", "use", "situation", "urgency", "speaker_style")
                      if k in scene}
        if len(listeners) == 1:
            conditions["listener"] = listeners[0]
        profile["units"] = {unit: {"conditions": conditions}}
    return {"profile": profile, "layers": [layer]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--franchise", required=True, type=identifier)
    parser.add_argument("--work", required=True, type=identifier)
    parser.add_argument("--edition", required=True, type=edition_id,
                        help="A catalogue edition ID, or original-release for a title-level project")
    language = parser.add_mutually_exclusive_group()
    language.add_argument("--locale", type=locale_tag, default="de-DE")
    language.add_argument("--all-locales", action="store_true",
                          help="Compare available locales with --find or --listed-tracks")
    parser.add_argument("--voice-details", action="store_true",
                        help="With --find voice, show tracks for an exact Steam or Apple TV listing")
    parser.add_argument("--term-sources", action="store_true",
                        help="With --find, list only terms and append their selected citations")
    parser.add_argument("--localization-line", type=identifier,
                        help="Select a catalogue language line, for example original")
    parser.add_argument("--term", action="append", default=[], help="Confirmed, in-scope catalogue term ID")
    parser.add_argument("--reuse", action="append", default=[], help="Explicitly reuse a term from the same continuity")
    parser.add_argument("--voice", action="append", default=[], help="Include one scoped voice evidence record for the selected locale")
    parser.add_argument("--fact", action="append", default=[], help="Include one confirmed fact in the selected continuity and work")
    distribution = parser.add_mutually_exclusive_group()
    distribution.add_argument("--steam-app", help="Bind Steam voice evidence to the exact Windows release")
    distribution.add_argument("--gog-product", type=gog_slug, help="Bind GOG voice evidence to the exact product slug")
    distribution.add_argument("--playstation-product", type=playstation_product_id,
                              help="Bind PlayStation voice evidence to the exact store product ID")
    distribution.add_argument("--apple-tv-offer", type=apple_tv_offer,
                              help="Bind audio evidence to the exact Apple TV country and catalogue ID")
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--out", type=Path)
    destination.add_argument("--listed-tracks", action="store_true",
                             help="Show explicitly listed media tracks without inferring availability")
    destination.add_argument("--find", help="List matching work facts, localized terms and scoped voice evidence as JSONL")
    parser.add_argument("--agent-out", type=Path, help="Additional compact UTF-8 JSONL for agents")
    parser.add_argument("--max-bytes", type=int, default=4096, help="Maximum bytes per agent line, including LF")
    parser.add_argument("--dialogue", type=Path, help="JSON with speaker, addressees and scene context")
    parser.add_argument("--unit", help="Copy direct dialogue cues to this exact SAID inventory ID")
    args = parser.parse_args()
    if args.voice_details and args.find is None:
        parser.error("--voice-details requires --find")
    if args.term_sources and args.find is None:
        parser.error("--term-sources requires --find")
    if args.all_locales and args.find is None and not args.listed_tracks:
        parser.error("--all-locales requires --find or --listed-tracks")
    try:
        if args.find is not None or args.listed_tracks:
            if args.dialogue or args.agent_out or args.term or args.voice or args.fact or args.reuse:
                raise ValueError("Use discovery separately from export selections")
            for record in export(args):
                sys.stdout.buffer.write((compact(record) + "\n").encode("utf-8"))
            return
        if args.dialogue and not args.agent_out:
            raise ValueError("--dialogue requires --agent-out")
        scene = json.loads(args.dialogue.read_bytes()) if args.dialogue else None
        if args.dialogue and not isinstance(scene, dict):
            raise ValueError("Expected a dialogue object")
        view = {} if args.agent_out else None
        bundle = export(args, scene=scene, view=view)
        frozen = blob(bundle)
        if args.agent_out:
            if (args.agent_out.exists() or args.agent_out.resolve() == args.out.resolve()
                    or not args.agent_out.parent.is_dir()):
                raise ValueError("Choose a distinct new agent file in an existing directory")
            brief = "".join(pages(bundle, frozen, view.get("notes", {}), view.get("dialogue"),
                                  limit=args.max_bytes)).encode("utf-8")
        with args.out.open("xb") as file:
            file.write(frozen)
        if args.agent_out:
            with args.agent_out.open("xb") as file:
                file.write(brief)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    print(f"Exported {args.franchise}/{args.work} for {args.locale}.")


if __name__ == "__main__":
    main()
