"""Directional address guidance and bounded, recoverable views of SDK exports."""

from hashlib import sha256
import json

from repository import digest, validate_register


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def pages(bundle, frozen, notes, dialogue=None, *, limit=4096, measure=None):
    """JSONL. Item i maps to the same position in the frozen SDK layer.

    measure(line) can count tokens for a caller's actual tokenizer. Include
    separators in the budget. Never cut a Unicode string or silently drop a row.
    """
    measure = measure or (lambda line: len(line.encode("utf-8")))
    production = bundle["profile"]["production"]
    header = {"v": 1, "sha256": sha256(frozen).hexdigest(),
              "work": production["work"], "edition": production["edition"],
              "franchise": production["franchise"], "line": production.get("active_localization_line")}
    entries = bundle["layers"][0]["entries"]
    header["count"] = len(entries)
    if dialogue:
        header["dialogue"] = dialogue

    def render(start, rows):
        return compact({**header, "start": start, "rows": rows}) + "\n"

    start, rows = 0, []
    for i, e in enumerate(entries):
        current = (e["id"] in (dialogue or {}).get("current_profiles", [])
                   and e.get("revealed_in") == {"work": production["work"]}
                   and e.get("predicate") == "lore_note" and e["subject"].startswith("character:"))
        if (e.get("revealed_in") and not current) or e["status"] != "confirmed":
            # Never include the value of an unresolved or spoiler-gated item.
            row = ["deferred", e["status"], e.get("revealed_in")]
        elif "check" in e:
            row = ["term", e["subject"], e["check"]["value"]]
            if e["id"] in notes:
                row.append(notes[e["id"]])
        else:
            row = [e["predicate"], e["subject"], e["value"]]
        if measure(render(start, rows + [row])) > limit:
            if rows:
                yield render(start, rows)
            start, rows = i, []
            if measure(render(start, [row])) > limit:
                raise ValueError(f"Budget too small for header and entry {i}. Increase it or narrow selection.")
        rows.append(row)
    if rows:
        yield render(start, rows)


# Rule IDs in the catalogue. Column order: familiar singular/plural, formal
# singular/plural. Some registers specify a contrast instead of a default.
RULES = {
    "de-DE": ("de", "familiar-singular familiar-plural formal-number-neutral formal-number-neutral"),
    "fr-FR": ("fr", "tu-familiar-singular vous-plural vous-polite-singular vous-plural"),
    "es-ES": ("es-es", "tu vosotros usted ustedes-formal"),
    "es-419": ("es-419", "tu ustedes usted ustedes"),
    "it-IT": ("it", "tu voi-plural lei voi-plural"),
    "nl-NL": ("nl", "familiar-singular familiar-plural polite polite"),
    "ru-RU": ("ru", "ty vy-plural vy-singular vy-plural"),
    "ja-JP": ("ja", "plain-style plain-style teineigo teineigo"),
}


def register(root, locale):
    for variant in ("dub", "general"):
        path = root / "locales" / locale / variant / "address.json"
        if path.is_file():
            raw = path.read_bytes()
            data = json.loads(raw)
            validate_register(data)
            if (data["locale"], data["variant"], data["category"]) != (locale, variant, "address"):
                raise ValueError("Address register identity mismatch")
            return {"path": path.relative_to(root).as_posix(), "sha256": digest(raw)}, {
                r["id"]: r for r in data["entries"] if r["evidence"] == "source_backed"}
    return None, {}


def validate_scene(scene):
    fields = {"speaker", "to", "use", "setting", "situation", "branch", "phase",
              "relationship", "stance", "history", "number", "context", "speaker_style", "urgency"}
    if not isinstance(scene, dict) or set(scene) - fields:
        raise ValueError("Unknown dialogue fields")
    for key in scene.keys() - {"to", "history"}:
        if not isinstance(scene[key], str) or not scene[key].strip():
            raise ValueError(f"Expected nonempty {key}")
    speaker, listeners = scene.get("speaker"), scene.get("to", [])
    if (not speaker or not isinstance(listeners, list)
            or not all(isinstance(t, str) and t.strip() for t in listeners)
            or len(set(listeners)) != len(listeners)):
        raise ValueError("Provide a speaker and a list of distinct addressees")
    number = scene.get("number", "plural" if len(listeners) > 1 else "singular" if listeners else "unknown")
    if number not in ("singular", "plural", "unknown") or (len(listeners) > 1 and number != "plural"):
        raise ValueError("Inconsistent addressee number")
    use = scene.get("use", "unknown")
    if use not in ("direct", "generic", "quoted", "self", "unknown"):
        raise ValueError("Invalid address use")
    return speaker, listeners, number, use


def _cue_note(scope, cues):
    """Describe one inference for the selected direction. Never select a form here."""
    if (len(cues) != 1 or scope.get("use") != "direct" or scope.get("number") != "singular"
            or scope.get("situation") not in ("private", "official", "public")
            or scope.get("setting") in (None, "", "unknown")):
        return None
    entry_id, cue = cues[0]
    note = cue.get("note_en")
    if (cue.get("evidence") != "inference" or not isinstance(note, str) or not note.strip()
            or cue.get("stance") not in ("familiar", "formal", "review")
            or any(not scope.get(k) or scope[k] != cue.get(k)
                   for k in ("locale", "setting", "situation", "speaker"))
            or not cue.get("listener") or scope.get("to") != [cue["listener"]]
            or cue["listener"] == scope["speaker"]):
        return None
    return {"entry": entry_id, "evidence": "inference", "note": note}


def address(args, scene, relations, *, cues=()):
    """Use a project decision only in the same direction and narrative state."""
    speaker, listeners, number, use = validate_scene(scene)
    scope = {k: getattr(args, k) for k in ("franchise", "work", "edition", "locale", "localization_line")}
    scope.update(speaker=speaker, to=sorted(listeners), number=number, use=use)
    for k in ("setting", "situation", "branch", "phase"):
        scope[k] = scene.get(k, "unknown")
    for field in ("speaker_style", "urgency", "stance", "relationship"):
        if field in scene:
            scope[field] = scene[field]
    key = sha256(compact(scope).encode()).hexdigest()
    result = {**{k: v for k, v in scene.items() if k != "history"},
              "number": number, "key": key, "status": "review"}
    source, rules = register(args.root, args.locale)
    if source:
        result["register"] = source
    history = scene.get("history", [])
    if not isinstance(history, list):
        raise ValueError("Expected an array of scoped address decisions")
    decisions = {}
    for record in history:
        if (not isinstance(record, dict) or set(record) != {"key", "rule", "ref"}
                or not all(isinstance(v, str) and v.strip() for v in record.values())):
            raise ValueError("Each address decision needs key, rule and ref")
        if record["key"] == key:
            decisions.setdefault(record["rule"], []).append(record["ref"])

    def review(reason):
        result["reason"] = reason
        return result

    if use != "direct" or speaker in listeners:
        return review("Resolve the actual speaker and addressee before selecting a direct form")
    if number == "unknown" or not listeners:
        return review("Missing addressee or number")
    if not source:
        return review("No register for this locale")
    urgent = (scene.get("urgency", "").casefold() in {"urgent", "emergency", "panic", "danger"}
              or scope["situation"].casefold() in {"emergency", "panic", "danger"})
    blunt = scene.get("speaker_style", "").casefold() in {"blunt", "terse", "rough"}
    if urgent or blunt:
        result["delivery"] = {"urgent": urgent, "blunt": blunt,
                              "guidance": "Consider a short line without a pronoun where idiomatic. "
                                          "A change of tone does not establish a change of address."}
    if len(decisions) > 1:
        return review("Conflicting project decisions")
    if args.locale not in RULES:
        return review("Consult local forms and titles in the register")
    prefix, choices = RULES[args.locale]
    options = [prefix + "-address-" + suffix for suffix in choices.split()]
    familiar, formal = options[int(number == "plural")::2]
    allowed = {familiar, formal}
    if args.locale == "de-DE" and number == "singular" and scope["setting"] == "historical":
        allowed.add("de-address-historical-ihr")
    if decisions:
        if any(scope[k] == "unknown" for k in ("setting", "situation", "branch", "phase")):
            return review("Complete the context before reusing a decision")
        rule = next(iter(decisions))
        if rule not in allowed:
            return review("Decision incompatible with number, setting or locale")
        result.update(status="project", refs=decisions[rule])
    else:
        stance = scene.get("stance", "unknown")
        situation = scope["situation"]
        relation = scene.get("relationship", "unknown")
        close = {"spouses", "parent-child", "siblings", "close-friends"}
        if relations:
            result["ties"] = sorted(relations)
        if urgent or blunt:
            return review("Check the speaker's usual voice and immediate situation before choosing a form")
        note = _cue_note(scope, cues) if stance == "unknown" else None
        if scope["setting"] != "modern" or situation not in ("private", "official", "public"):
            if note is not None:
                result["cue"] = note
            return review("Check setting, titles and scene convention")
        if stance in ("familiar", "formal"):
            rule = familiar if stance == "familiar" else formal
        elif stance != "unknown":
            return review("Marked or ambiguous speaker stance")
        elif cues and number == "singular":
            if len(cues) != 1:
                return review("Check competing pair-specific cues")
            if note is None:
                return review("Check cue scope and speaker direction")
            result["cue"] = note
            cue = cues[0][1]
            if cue["stance"] not in ("familiar", "formal"):
                return review("The relationship alone does not establish a form of address")
            rule = familiar if cue["stance"] == "familiar" else formal
        elif situation == "private" and (relation in close or
                (relation == "unknown" and number == "singular" and len(relations) == 1 and relations <= close)):
            rule = familiar
        elif situation == "official" and relation in ("strangers", "professional-distance"):
            rule = formal
        else:
            return review("Need evidence for this direction, role and relationship phase")
        result["status"] = "suggestion"
    if rule not in rules:
        raise ValueError("Missing address rule " + rule)
    entry = rules[rule]
    result["rule"] = rule
    if args.locale == "ja-JP":
        result["style"] = rule.removeprefix("ja-address-")
        result["note"] = "Check predicate politeness, honorifics and omission of pronouns"
    elif args.locale == "it-IT":
        result["form"] = entry["reduced"]
    else:
        result["form"] = entry.get("standard") or entry.get("form") or entry.get("value")
    for field in ("agreement", "paradigm", "conditions"):
        if entry.get(field):
            result[field] = entry[field]
    return result
