"""Canonical omissions and inheritance for profile data."""

from collections import Counter
import re


BOILERPLATE = re.compile(
    r"\b(?:permission(?:s|ed)?|legally|legality|lawful|disclaimers?|not[\s_-]+affiliated"
    r"|licen[cs]e[\s_-]+pending|pending[\s_-]+licen[cs]e"
    r"|(?:no|without)[\s_-]+(?:any[\s_-]+)?game[\s_-]+(?:content|assets|payloads)"
    r"|(?:game[\s_-]+(?:content|assets|payloads)|hook[\s_-]+binaries).{0,80}\b(?:are|is) (?:bundled|shipped)"
    r"|owner(?:'s)?\s+(?:holds|authorizes|has|own (?:copy|disc))"
    r"|(?:no|without a) licen[cs]e grant|copyright[\s_-]+notice|all rights reserved)\b",
    re.IGNORECASE,
)
RELEASE_FIELDS = {"public_release_allowed", "release_status", "release_status_meaning",
                  "public_catalog_eligible", "public_release_blockers", "release_flag"}
BOILERPLATE_FIELDS = RELEASE_FIELDS | {
    "access_method", "access", "accessed", "accessed_on", "attestation_date", "retrieved", "retrieved_on",
    "authoring_policy", "delivery_policy", "delivery_profile", "research_method", "source_registry",
    "game_content_included", "bundled_game_assets", "weights_included", "redistribution",
    "runtime_adapter_implemented_by_this_task", "validation_executed_by_this_task", "hash_evidence",
    "roundtrip_scope_note", "status_semantics", "read_status", "original_ref",
    "disclaimer", "disclaimers", "permission", "permissions", "legality", "provenance",
    "legal_notice", "legal_notes", "release_notes", "release_policy", "provenance_note",
    "license", "licence", "license_notes", "license_status", "license_evidence", "license_url",
    "source_note", "provenance_narrative", "verification_narrative",
}
INHERITED = {"assets", "engine", "language_switching", "mod_injection", "packaging"}
SOURCE_FIELDS = {"source", "sources", "source_references", "additional_sources", "supporting_sources",
                 "implementation_reference", "edition_source", "reveal_source", "label_en_source",
                 "credit_spelling_source", "field_evidence"}
LOCATOR_FIELDS = {"id", "source_id", "ref", "url", "verification_url", "sha256", "commit",
                  "revision", "build", "build_id", "offset", "page", "locator", "confidence"}
TEXT_FIELDS = {"note", "note_en", "summary", "mitigation", "scope", "description", "description_en",
               "rule", "statement", "policy_en", "coverage_note_en", "warning", "guidance", "text_en"}
FACT_FIELDS = TEXT_FIELDS | {"finding", "preservation", "replacement", "contract", "repair"}
ADVICE = re.compile(
    r"^(?:do not|never|always|avoid|prefer|preserve|verify|ensure|inspect|select|treat|check|keep|"
    r"test|apply|compare|choose|match|bind)\b|\bmust be original or owner supplied\b",
    re.IGNORECASE,
)
EMPTY_DEFAULTS = {"inherits", "parents", "entries", "known_pitfalls", "negative_guards",
                  "version_markers", "structure_hashes", "editions", "source_references",
                  "sdk_adapters", "test_receipt", "evidence", "policy"}
_DROP = object()


def boilerplate_matches(value):
    return BOILERPLATE.search(value.replace("_", " "))


def _without_boilerplate(value, in_prose, dropped):
    if not boilerplate_matches(value):
        return value
    dropped["boilerplate"] += 1
    if not in_prose:
        return _DROP
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", value)
    remaining = " ".join(sentence for sentence in sentences if not boilerplate_matches(sentence))
    return remaining or _DROP


def _without_advice(value, dropped):
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", value)
    remaining = [sentence for sentence in sentences if not ADVICE.search(sentence)]
    if len(remaining) != len(sentences):
        dropped["policy prose"] += len(sentences) - len(remaining)
    return " ".join(remaining) or _DROP


def _source_record(value, field):
    return (isinstance(value.get("url"), str) and ("ref" in value or field in SOURCE_FIELDS)
            or field in SOURCE_FIELDS and ("ref" in value or "source_id" in value))


def _clean(value, dropped, *, bible=False, field=None, path=(), in_stage=False):
    if isinstance(value, str):
        if field == "reveal_policy" and value == (
                "Conservative publication-context boundary; this target does not establish first appearance."):
            dropped["status prose"] += 1
            return "publication_context_only"
        if field == "text_en" and value == (
                "This research scope keeps this publication separate from game-story assertions; "
                "the assignment does not establish an official canon ruling."):
            dropped["status prose"] += 1
            return "Separate publication continuity; official canon unconfirmed."
        value = _without_boilerplate(value, field in FACT_FIELDS, dropped)
        if not bible and field in FACT_FIELDS and value is not _DROP:
            return _without_advice(value, dropped)
        return value
    if isinstance(value, list):
        records = []
        seen = set()
        for item in value:
            clean = _clean(item, dropped, bible=bible, field=field, path=path, in_stage=in_stage)
            if clean is not _DROP and not (field in SOURCE_FIELDS and clean == {}):
                if field in SOURCE_FIELDS:
                    token = repr(clean)
                    if token in seen:
                        dropped["duplicate source"] += 1
                        continue
                    seen.add(token)
                records.append(clean)
        return records
    if not isinstance(value, dict):
        return value

    record = _source_record(value, field)
    result = {}
    for key, child in value.items():
        if bible and key == "release_status" and path and path[-1] != "layer":
            # This describes a work's lifecycle, independent of catalog inclusion.
            if "work_status" not in value:
                clean = _clean(child, dropped, bible=bible, field="work_status", path=path)
                if clean is not _DROP:
                    result["work_status"] = clean
            dropped["release metadata"] += 1
            continue
        if key in BOILERPLATE_FIELDS or boilerplate_matches(key) or child == "document_only_no_bypass":
            dropped["release metadata" if key in RELEASE_FIELDS else "boilerplate"] += 1
            continue
        if not bible and key in {"mitigation", "safety"}:
            dropped["policy prose"] += 1
            continue
        if record and (key not in LOCATOR_FIELDS or key in {"ref", "locator"} and value.get("url")
                       and not (key == "ref" and not value.get("id") and isinstance(child, str)
                                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", child)
                                or key == "locator" and _locator(child))):
            dropped["source annotation"] += 1
            continue
        if field in SOURCE_FIELDS and isinstance(child, str) and key in TEXT_FIELDS:
            dropped["source annotation"] += 1
            continue
        if key == "source" and isinstance(child, str) and _narrative_source(child):
            dropped["source annotation"] += 1
            continue
        if in_stage and key == "note" and value.get("status") == "unverified" and isinstance(child, str):
            scope = re.fullmatch(r"No [^.]+\. Scope is ([^;]+); no retail proof was identified\.", child)
            if scope:
                if "scope" not in value:
                    result["scope"] = scope[1]
                dropped["status prose"] += 1
                continue
        if in_stage and key == "note" and value.get("status") in {"unverified", "not_verified_for_production"} \
                and isinstance(child, str) and _default_stage_note(child):
            dropped["status prose"] += 1
            continue
        if key == "status" and in_stage and child == "not_verified_for_production":
            child = "unverified"
            dropped["status prose"] += 1
        cleaned = _clean(child, dropped, bible=bible, field=key, path=(*path, key),
                         in_stage=in_stage or key == "roundtrip_status")
        if cleaned is not _DROP:
            result[key] = cleaned
    return result


def _locator(value):
    return type(value) is int or isinstance(value, str) and bool(re.fullmatch(
        r"(?i)(?:p(?:age)?\.?\s*)?\d+(?:[-–]\d+)?|(?:offset\s+)?0x[0-9a-f]+|#[\w.-]+", value))


def _narrative_source(value):
    if value.startswith(("https://", "http://")):
        return False
    return bool(boilerplate_matches(value) or re.match(
        r"(?i)(?:historical (?:observations|owner)|checkpoint conversion|original-disc and|verified on\b|source-bound (?:observations|probes))", value))


def _default_stage_note(value):
    return bool(re.match(r"(?i)(?:No\b|Needs\b|Requires\b|Run\b|Check\b|Test\b|Compare\b|Unverified\b)", value)
                and not re.search(r"\d|\.[a-z][a-z]+\b|https?://", value, re.I))


def _defaults(value, dropped, baseline=None):
    if isinstance(value, list):
        return [_defaults(child, dropped) for child in value]
    if not isinstance(value, dict):
        return value
    base = baseline if isinstance(baseline, dict) else {}
    result = {}
    for key, child in value.items():
        if key == "editions":
            result[key] = child
            continue
        cleaned = _defaults(child, dropped, base.get(key))
        # Null and empty arrays can explicitly mask an inherited value.
        has_base = key in base
        if not has_base and key != "differences" and (
                cleaned is None or cleaned == {} or cleaned == [] and key in EMPTY_DEFAULTS
                             or key == "preserve_ambiguity" and cleaned is False):
            dropped["default"] += 1
            continue
        result[key] = cleaned
    return result


def overlay(base, delta):
    result = dict(base)
    for key, value in delta.items():
        previous = result.get(key)
        result[key] = overlay(previous, value) if isinstance(previous, dict) and isinstance(value, dict) else value
    return result


def _same(value, previous):
    if type(value) is not type(previous):
        return False
    if isinstance(value, dict):
        return value.keys() == previous.keys() and all(_same(child, previous[key])
                                                       for key, child in value.items())
    if isinstance(value, list):
        return len(value) == len(previous) and all(_same(a, b) for a, b in zip(value, previous))
    return value == previous


def _subtract(delta, base, dropped):
    if not isinstance(delta, dict) or not isinstance(base, dict):
        return delta
    result = {}
    for key, value in delta.items():
        if key not in base:
            result[key] = value
            continue
        previous = base[key]
        if _same(value, previous):
            dropped["inherited"] += 1
            continue
        if isinstance(value, dict) and isinstance(previous, dict):
            reduced = _subtract(value, previous, dropped)
            if not reduced:
                continue
            value = reduced
        result[key] = value
    return result


def game_data(obj, inherited=None):
    dropped = Counter()
    obj = _clean(obj, dropped)
    baseline = inherited or {}
    base = {key: baseline[key] for key in INHERITED if key in baseline}
    obj = _defaults(obj, dropped, base)
    for key, parent in base.items():
        if key in obj:
            rest = _subtract({key: obj[key]}, {key: parent}, dropped)
            obj.pop(key)
            obj.update(rest)
    if "editions" in obj:
        title = overlay(base, {key: value for key, value in obj.items() if key != "editions"})
        editions = obj["editions"]
        if editions == []:
            obj.pop("editions")
            dropped["default"] += 1
            return obj, dropped
        for edition in editions if isinstance(editions, list) else ():
            if (isinstance(edition, dict) and isinstance(edition.get("differences"), dict)
                    and not edition.get("inherits")):
                delta = _defaults(edition["differences"], dropped, title)
                edition["differences"] = _subtract(delta, title, dropped)
    return obj, dropped


def bible_data(obj):
    dropped = Counter()
    clean = _clean(obj, dropped, bible=True)
    entries = clean.pop("entries", [])
    clean = _defaults(clean, dropped)
    # Entries inherit the local layer scope. Other parent scopes use the Bible resolver.
    scope = clean.get("layer", {}).get("scope_defaults", {})
    texts = {entry["text_en"] for entry in entries if isinstance(entry.get("text_en"), str)}
    _drop_duplicate_summaries(clean, texts, dropped)
    for source in entries:
        entry = _defaults(source, dropped, {"scope": scope})
        _drop_duplicate_summaries(entry, {entry.get("text_en")}, dropped)
        if isinstance(entry.get("scope"), dict):
            rest = _subtract(entry["scope"], scope, dropped)
            if rest:
                entry["scope"] = rest
            else:
                entry.pop("scope")
        clean.setdefault("entries", []).append(entry)
    return clean, dropped


def _drop_duplicate_summaries(value, texts, dropped):
    if isinstance(value, dict):
        for key in ("summary_en", "description_en"):
            if isinstance(value.get(key), str) and value[key] in texts:
                del value[key]
                dropped["duplicate text"] += 1
        for child in value.values():
            _drop_duplicate_summaries(child, texts, dropped)
    elif isinstance(value, list):
        for child in value:
            _drop_duplicate_summaries(child, texts, dropped)
