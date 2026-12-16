
"""Export selected catalogue terms and voice evidence into a local SAID text job."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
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


def origin(row, layer, path, digest):
    url = row["source"].get("url")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError(f"{row['id']} needs a cited HTTPS source")
    return {"ref": f"catalogue:{path}#{row['id']}", "revision": str(layer["revision"]),
            "sha256": digest, "url": url}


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
        if (donor_id == args.work or donor.get("id") != donor_id or donor.get("medium") != "game"
                or not set(work["continuities"]) & set(donor.get("continuities", []))):
            raise ValueError(f"{row['id']} needs another game in this continuity")
        require_scope(layer.get("scope_defaults", {}), row["id"], args, donor, None)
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


def chosen_edition(args, root_path, work):
    if args.edition == "original-release":
        return None
    references = work.get("editions", [])
    for inline in references:
        if isinstance(inline, dict) and inline.get("id") == args.edition:
            return inline

    subject = "edition:" + args.edition
    if subject in references:
        franchise, _ = lookup(args.root, root_path + "/franchise.json")
        matches = [row for row in franchise.get("entries", [])
                   if row.get("kind") == "edition" and row.get("subject", {}).get("id") == subject
                   and args.work in row.get("scope", {}).get("works", [])]
        if len(matches) == 1:
            return matches[0]
    raise ValueError("Edition is not in this work's catalogue")


def edition_matches_store(edition, scope):
    for source in [edition.get("source"), *edition.get("sources", []), *edition.get("additional_sources", [])]:
        if not isinstance(source, dict) or not isinstance(source.get("url"), str):
            continue
        url = urlsplit(source["url"])
        if url.scheme != "https":
            continue
        path = url.path.strip("/").split("/")
        if scope["store"] == "steam" and url.hostname == "store.steampowered.com":
            if path[:2] == ["app", scope["store_app_id"]]:
                return True
        if scope["store"] == "gog" and url.hostname == "www.gog.com":
            if len(path) >= 2 and path[-2:] == ["game", scope["store_product_slug"]]:
                return True
        if scope["store"] == "playstation" and url.hostname == "store.playstation.com":
            if len(path) == 3 and path[1:] == ["product", scope["store_product_id"]]:
                return True
        if scope["store"] == "apple-tv" and url.netloc == "tv.apple.com" and len(path) == 4:
            if path[1] in {"movie", "show", "episode"} and f"{path[0]}:{path[3]}" == scope["store_product_id"]:
                return True
    return False


def voice_entry(row, source, args, edition):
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
    elif kind not in {"work", "conflict"}:
        raise ValueError(f"{row['id']} does not have a supported project scope")
    status = row["status"]
    if kind != "distribution" and status == "confirmed":
        status = "candidate"
    return {"id": row["id"], "revision": int(source["revision"]), "kind": "world_fact",
            "status": status, "source": source, "subject": row["subject"]["id"],
            "scope": {"locales": [args.locale]}, "predicate": "voice_availability", "value": value}


def discover(args, root_path, work, facts, work_path):
    """Return selectable IDs only, without exporting a whole catalogue."""
    needle = args.find.casefold()
    terms = localized_entries(args, root_path, discover=True)
    for row, layer, path, sha in terms.values():
        if row.get("revealed_in"):
            continue
        try:
            item = term_entry(row, origin(row, layer, path, sha), layer, args, work, False)
        except ValueError:
            continue
        subject = row.get("character", item["subject"])
        if needle in " ".join((subject, row["target"], row["id"])).casefold():
            yield ["term", row["id"], subject, row["target"]]
    for row, layer, path, sha in facts.values():
        if row.get("revealed_in") or (path != work_path and not character_note(row)):
            continue
        try:
            item = fact_entry(row, origin(row, layer, path, sha), layer, args, work)
        except ValueError:
            continue
        label = row["subject"].get("label_en", "")
        if needle in " ".join((item["subject"], label, item["value"])).casefold():
            yield ["fact", row["id"], item["subject"], label]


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
    facts = {}
    if args.fact or scene is not None or getattr(args, "find", None) is not None:
        for doc, path, sha in fact_sources(args, root_path, work, document, work_path, work_digest):
            for row in doc.get("entries", []):
                if row["id"] in facts:
                    raise ValueError(f"Duplicate catalogue ID {row['id']}")
                facts[row["id"]] = row, doc["layer"], path, sha
    if getattr(args, "find", None) is not None:
        return list(discover(args, root_path, work, facts, work_path))
    entries = []
    participants, described, relations = set(), set(), set()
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
                    or row["evidence"] != "source_backed" or row.get("revealed_in")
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
                if len(people) == 1:
                    described.update(people)
                    if row["subject"].get("label_en"):
                        view.setdefault("people", {})[next(iter(people))] = row["subject"]["label_en"]
                if len(people) == 2 and people == participants and row.get("relationship"):
                    relations.add(row["relationship"])
    terms = localized_entries(args, root_path, participants) if args.term or args.reuse or participants else {}
    for selected, reused in [(value, False) for value in args.term] + [(value, True) for value in args.reuse]:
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
    for selected in args.voice:
        row = voices[selected]
        entries.append(voice_entry(row, origin(row, work_layer, work_path, work_digest), args, edition))
    if args.fact:
        for selected in args.fact:
            row, layer, path, sha = facts[selected]
            entries.append(fact_entry(row, origin(row, layer, path, sha), layer, args, work))
    if scene is not None:
        guidance = address(args, scene, relations)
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
    parser.add_argument("--locale", type=locale_tag, default="de-DE")
    parser.add_argument("--localization-line", type=identifier,
                        help="Select a catalogue language line, for example original")
    parser.add_argument("--term", action="append", default=[], help="Confirmed, in-scope catalogue term ID")
    parser.add_argument("--reuse", action="append", default=[], help="Explicitly reuse a term from the same continuity")
    parser.add_argument("--voice", action="append", default=[], help="Include one scoped German voice evidence record")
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
    destination.add_argument("--find", help="List matching work facts and localized terms as JSONL")
    parser.add_argument("--agent-out", type=Path, help="Additional compact UTF-8 JSONL for agents")
    parser.add_argument("--max-bytes", type=int, default=4096, help="Maximum bytes per agent line, including LF")
    parser.add_argument("--dialogue", type=Path, help="JSON with speaker, addressees and scene context")
    parser.add_argument("--unit", help="Copy direct dialogue cues to this exact SAID inventory ID")
    args = parser.parse_args()
    try:
        if args.find is not None:
            if args.dialogue or args.agent_out or args.term or args.voice or args.fact or args.reuse:
                raise ValueError("Use --find separately from export selections")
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
