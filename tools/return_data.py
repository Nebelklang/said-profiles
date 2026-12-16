"""Project research returns onto the catalog's data schemas."""

from collections import Counter
from pathlib import PurePosixPath
import re

from compaction import bible_data, boilerplate_matches, game_data
from repository import BIBLE, LANGUAGE_TAG, MEDIA, REGISTER, RESEARCH_SCHEMAS, has_source, require


REGISTER_FIELDS = {
    "id", "form", "standard", "reduced", "spellings", "register", "subtype", "function",
    "conditions", "frequency", "orthography_class", "regional_scope", "region_scope",
    "documented_region", "tier", "tier_evidence", "tier_authority", "entry_kind",
    "paradigm", "agreement", "transition", "automatic_switch", "ipa", "evidence", "value",
}

# Format tokens and timing units from the corresponding format records.
MEDIA_FACTS = {
    "ass": {"syntax": "ASS", "resolution_ms": 10, "styles": True},
    "ssa": {"syntax": "SSA", "resolution_ms": 10, "styles": True},
    "cea-608": {"carriage": "video_field", "parity": True},
    "cea-708": {"carriage": "DTVCC", "addressing": "service"},
    "dfxp": {"syntax": "TTML", "timing": "profile_dependent"},
    "ebu-stl": {"headers": ["GSI", "TTI"], "fps": [25, 30], "character_table": "CCT"},
    "ebu-tt-d": {"syntax": "XML", "time_base": "media"},
    "imsc-1.1": {"syntax": "TTML", "encoding": "utf-8", "profiles": ["text", "image"]},
    "pac": {"timing": "frame_labels"},
    "scc": {"payload": "CEA-608", "representation": "hex", "timing": "frame_labels"},
    "srt": {"resolution_ms": 1, "decimal_separator": ",", "frame_rate_required": False},
    "ttml": {"syntax": "XML", "time_units": ["h", "m", "s", "ms", "f", "t"]},
    "webvtt": {"encoding": "utf-8", "resolution_ms": 1, "decimal_separator": "."},
    "aaf-audio-interchange": {"storage": "AAF-SS"},
    "adm-bwf": {"audio": "PCM", "metadata": "ADM_XML"},
    "apple-audio-delivery": {"timing_unit": "seconds"},
    "atsc-a85": {"timing_unit": "seconds"},
    "broadcast-wave": {"container": "RIFF/WAVE", "metadata": "bext", "time_reference": "samples_since_midnight"},
    "cappella-rythmo": {"timing": "picture_relative"},
    "channel-layout-51": {"channel_count": 6},
    "channel-layout-71": {"channel_count": 8},
    "dcp-audio": {"audio_container": "MXF", "metadata": "XML", "timing_unit": "picture_edit_units"},
    "delivery-naming-manifest": {"alignment_fields": ["picture_rate", "timecode_mode", "sample_alignment"]},
    "dolby-atmos-bed": {"timing_unit": "samples", "object_metadata": True},
    "dubbing-take-sheet": {"timing": "receiver_timecode"},
    "ebu-r128": {"measurement": "integrated_programme_loudness"},
    "imf-audio": {"audio_container": "MXF", "metadata": "XML", "audio_edit_rate": "sample_rate"},
    "itu-bs1770": {"measurements": ["loudness", "true_peak"]},
    "ixml-production-metadata": {"metadata": "XML", "encoding": "utf-8", "chunk": "iXML"},
    "me-dialogue-stems": {"container": "WAVE", "roles": ["dialogue", "M&E"]},
    "mosaic-rythmo": {"timing_resolution_frames": [1, 10]},
    "netflix-audio-delivery": {"container": "BWAV_ADM", "roles": ["dialogue", "M&E"]},
    "netflix-ttal": {"syntax": "JSON", "encoding": "utf-8", "timing_unit": "frames"},
    "omf-audio-interchange": {"timing_unit": "samples", "handle_unit": "picture_frames"},
    "smpte-timecode": {"carriers": ["LTC", "VITC"], "counts": ["frames", "frame_pairs"]},
    "voiceq-exchange": {"tabular_import_rate": "project_fps", "tabular_import_version": "VSI-9.1.1"},
    "w3c-dapt": {"syntax": "XML", "encoding": "utf-8", "time_base": "media"},
    "wbd-component-audio": {"timing_unit": "seconds"},
}
TOKEN = re.compile(r"[A-Za-z0-9.+_&:/*-]{1,100}")


def compact_bible(obj):
    require(obj.get("schema") == BIBLE, "unknown Bible layer schema")
    entries = obj.get("entries", [])
    require(isinstance(entries, list) and all(isinstance(row, dict) for row in entries),
            "invalid Bible entries")
    kept = [row for row in entries if has_source(row.get("source"))]
    obj = {key: value for key, value in obj.items() if key not in {
        "research_policy", "catalogue_policy", "policies", "reference_supplements",
    }}
    defaults = Counter()
    if isinstance(obj.get("layer"), dict) and "revision" not in obj["layer"]:
        obj["layer"] = {**obj["layer"], "revision": 1}
        defaults["initial layer revision"] += 1
    obj["entries"] = []
    for row in kept:
        clean = {key: value for key, value in row.items() if key not in ("verbatim", "literal_attestation")}
        target = clean.get("target")
        if isinstance(target, dict) and set(target) == {"form"}:
            clean["target"] = target["form"]
        if clean.get("kind") == "localization_decision" and clean.get("target") is None:
            defaults["unattested localization targets"] += 1
            continue
        source = clean.get("source")
        url = source.get("url") if isinstance(source, dict) else None
        if isinstance(url, str) and boilerplate_matches(url) and isinstance(source.get("ref"), str):
            ref = re.sub(r"\blanguage disclaimer\b", "language notice", source["ref"], flags=re.I)
            if ref != source["ref"] and not boilerplate_matches(ref):
                clean["source"] = {"ref": ref}
        obj["entries"].append(clean)
    compacted, counts = bible_data(obj)
    counts.update(defaults)
    if len(kept) != len(entries):
        counts["entries without source"] += len(entries) - len(kept)
    return compacted, counts


def short_source(source):
    sources = source if isinstance(source, list) else [source]
    for row in sources:
        if has_source(row):
            url, reference = row.get("url"), row.get("ref")
            if isinstance(url, str) and url and not boilerplate_matches(url):
                return {"url": url}
            if isinstance(reference, str) and reference and not boilerplate_matches(reference):
                return {"ref": reference}
            if (isinstance(url, str) and url.startswith("https://learnenglish.britishcouncil.org/")
                    and url.endswith("/modals-permission-obligation")):
                return {"ref": "British Council LearnEnglish B1-B2 modal verbs"}
    return None


RESEARCH_ANNOTATIONS = {
    "schema", "kind", "id", "category", "locale", "family", "topic", "evidence", "confidence",
    "source", "sources", "source_refs", "source_urls", "citations", "references", "notes", "notes_en", "comment",
    "summary", "rationale", "methodology", "limitations", "open_questions", "tts_note", "verified_at",
}


def research_location(parts):
    payload = parts[1:] if parts[0] == "dateien" else parts
    if len(payload) == 3 and payload[0] == "models" and payload[1] in ("registry", "asr", "g2p", "drama3"):
        return "model_registry"
    if len(payload) == 4 and payload[0] == "locales" and payload[2] == "pronunciation":
        return "pronunciation"
    if payload[0] == "locales" and len(payload) in (3, 4):
        if payload[1] == "_shared" or len(payload) == 3 or payload[2] in ("subtitles", "terminology"):
            return "locale_research"
        if payload[2] == "register" and PurePosixPath(payload[-1]).stem in ("lipsync", "profanity_tiers"):
            return "locale_research"
    return None


def compact_research(obj, kind, parts, registry):
    if obj.get("schema") == RESEARCH_SCHEMAS[kind] and isinstance(obj.get("entries"), list) and all(
            isinstance(row, dict) and isinstance(row.get("facts"), dict) for row in obj["entries"]):
        return obj, Counter()
    payload = parts[1:] if parts[0] == "dateien" else parts
    key = PurePosixPath(payload[-1]).stem.replace("_", "-").lower()
    result = {"schema": RESEARCH_SCHEMAS[kind], "id": key}
    if kind == "model_registry":
        result["family"] = "registry" if payload[1] == "drama3" else payload[1]
        if payload[1] == "drama3":
            result["id"] = "drama3-" + key
    elif LANGUAGE_TAG.fullmatch(payload[1]):
        result["locale"] = payload[1]
    refs = {**{key: source["url"] for key, source in registry.items()}, **dict(source_ids(obj))}
    counts = Counter()

    def citation(row):
        evidence = row.get("evidence")
        for parent in (row, evidence if isinstance(evidence, dict) else {}):
            for name in ("source", "sources", "references", "citations", "source_refs", "source_urls", "url"):
                value = parent.get(name)
                options = value if isinstance(value, list) else [value]
                for option in options:
                    if isinstance(option, dict):
                        urls = public_urls(option)
                        source = short_source(option) or next(({"url": url} for url in urls
                                                               if not boilerplate_matches(url)), None)
                    elif isinstance(option, str):
                        url = refs.get(option, option)
                        source = short_source({"url": url}) if url.startswith(("https://", "http://")) else None
                    else:
                        source = None
                    if source:
                        return source
        return None

    names = ("entries", "rules", "items", "records", key.replace("-", "_"))
    collection = next((name for name in names if isinstance(obj.get(name), list)
                       and all(isinstance(row, dict) for row in obj[name])), None)
    require(collection is not None or kind != "pronunciation", "pronunciation return needs a rule or entry list")
    rows = obj[collection] if collection else [obj]
    entries = []
    for row in rows:
        source = citation(row)
        if not source:
            counts["entries without source"] += 1
            continue
        entry_id = row.get("id", row.get("locale", key if not collection else None))
        require(isinstance(entry_id, str) and entry_id, f"{kind} entry has no ID")
        fields = row.get("facts") if isinstance(row.get("facts"), dict) else row
        facts, dropped = game_data({name: value for name, value in fields.items()
                                    if name not in RESEARCH_ANNOTATIONS})
        counts.update(dropped)
        if not facts:
            counts["entries without facts"] += 1
            continue
        evidence = row.get("evidence")
        if isinstance(evidence, dict):
            evidence = evidence.get("classification", evidence.get("basis"))
        if not isinstance(evidence, str) or evidence not in ("source_backed", "inference", "unverified"):
            evidence = "inference"
        counts["annotations"] += len(row.keys() & RESEARCH_ANNOTATIONS)
        entries.append({"id": entry_id, "source": source, "evidence": evidence, "facts": facts})
    result["entries"] = entries
    return result, counts


def compact_register(obj, variant):
    require(obj.get("schema") == REGISTER, "unknown register schema")
    entries = obj.get("entries")
    require(isinstance(entries, list) and all(isinstance(row, dict) for row in entries), "invalid register entries")
    counts = Counter()
    compact = []
    for row in entries:
        source = short_source(row.get("source"))
        if not source:
            counts["entries without source"] += 1
            continue
        fields = {key: value for key, value in row.items() if key in REGISTER_FIELDS
                  and value is not None and value != [] and value != {}}
        if isinstance(fields.get("id"), str):
            fields["id"] = fields["id"].lower()
        if (row.get("id") == "en-gb-address-given-name" and isinstance(fields.get("conditions"), str)
                and boilerplate_matches(fields["conditions"])):
            fields["conditions"] = "Story-established consent, familiarity or deliberate breach. Relationship continuity across scenes."
        if fields.get("form") == fields.get("standard"):
            fields.pop("form", None)
        if "tier" not in fields and row.get("editorial_tier"):
            fields["tier"] = row["editorial_tier"]
            if row.get("editorial_tier_evidence"):
                fields["tier_evidence"] = row["editorial_tier_evidence"]
        if not any(fields.get(key) for key in ("form", "standard", "reduced", "value", "spellings")):
            context = {key: value for key in ("review_flags", "contextual_dimensions")
                       if (value := fact_value(row.get(key)))}
            dimensions = row.get("contextual_dimensions")
            speech_act = dimensions.get("speech_act") if isinstance(dimensions, dict) else None
            if isinstance(speech_act, str) and TOKEN.fullmatch(speech_act.replace(" ", "-")):
                context["speech_act"] = speech_act.replace(" ", "-")
            if row.get("transformation_kind") == "accent_scope_no_text_rewrite":
                context["transformation"] = row["transformation_kind"]
                if isinstance(row.get("region"), list):
                    context["region"] = row["region"]
            if context:
                fields["value"] = context
            elif row.get("entry_type") == "checker_rule":
                counts["editorial checker notes"] += 1
                continue
        counts["annotations"] += len(row.keys() - fields.keys() - {"source"})
        compact.append({**fields, "source": source})
    return {"schema": REGISTER, "locale": obj.get("locale"), "variant": obj.get("variant", variant),
            "category": obj.get("category"), "entries": compact}, counts


def public_urls(value):
    if isinstance(value, str):
        if re.fullmatch(r"https?://[^\s]+", value):
            yield value
    elif isinstance(value, list):
        for entry in value:
            yield from public_urls(entry)
    elif isinstance(value, dict):
        for entry in value.values():
            yield from public_urls(entry)


def source_ids(value):
    if isinstance(value, list):
        for child in value:
            yield from source_ids(child)
    if isinstance(value, dict):
        url = value.get("url")
        key = value.get("id") or value.get("source_id") or value.get("ref")
        if isinstance(key, str) and isinstance(url, str) and url.startswith(("https://", "http://")):
            yield key, url
        for child in value.values():
            yield from source_ids(child)


def fact_value(value):
    if isinstance(value, dict):
        return {key: compact for key, child in value.items() if TOKEN.fullmatch(key)
                and (compact := fact_value(child)) is not None}
    if isinstance(value, list):
        return [compact for child in value if (compact := fact_value(child)) is not None]
    if type(value) in (bool, int, float) or isinstance(value, str) and TOKEN.fullmatch(value):
        return value
    return None


def compact_media(obj, guidance=False, catalog=None):
    require(guidance or obj.get("schema") == MEDIA, "unknown media schema")
    if not guidance and "format_id" not in obj and "id" in obj:
        return compact_media_spec(obj, catalog or {})
    identifier = obj.get("guidance_id" if guidance else "format_id")
    if "facts" in obj and not guidance:
        return obj, Counter()
    result = {"schema": MEDIA, "format_id": identifier, "name": obj.get("title" if guidance else "name"),
              "category": "timed_text_delivery_rules" if guidance else obj.get("category")}
    if isinstance(obj.get("spec"), dict):
        spec = {key: obj["spec"][key] for key in ("owner", "version", "url") if obj["spec"].get(key)}
        if spec:
            result["spec"] = spec
    if obj.get("file_extensions"):
        result["file_extensions"] = obj["file_extensions"]
    facts = dict(MEDIA_FACTS.get(identifier, {}))
    rules = obj.get("rules" if guidance else "details", [])
    registry = dict(source_ids(obj))
    structured = []
    for row in rules:
        value = fact_value(row.get("values" if guidance else "value"))
        if value is None or value == {} or value == []:
            continue
        refs = row.get("source_refs", row.get("sources", []))
        urls = sorted({registry[ref] for ref in refs if isinstance(ref, str) and ref in registry})
        if urls and row.get("id"):
            rule = {"id": row["id"], "value": value, "sources": urls}
            if isinstance(row.get("scope"), str) and len(row["scope"]) <= 110:
                rule["scope"] = row["scope"]
            if row.get("evidence"):
                rule["evidence"] = row["evidence"]
            structured.append(rule)
    if structured:
        facts["rules"] = structured
    result["facts"] = facts
    result["sources"] = sorted(set(public_urls(obj.get("sources", []))) | set(public_urls(obj.get("evidence", {})))
                               | set(public_urls(result.get("spec", {}))))
    counts = Counter()
    counts["annotations"] = len(obj.keys() - result.keys())
    counts["unstructured notes"] = len(rules) - len(structured)
    return result, counts


def compact_media_spec(obj, catalog):
    identifier = obj["id"]
    require(isinstance(identifier, str) and identifier and isinstance(obj.get("kind"), str),
            "invalid media specification identity")
    refs = {**{key: row["url"] for key, row in catalog.items()}, **dict(source_ids(obj))}
    parts = {key: obj[key] for key in ("fields", "time_base") if isinstance(obj.get(key), dict) and obj[key]}
    if isinstance(obj.get("pitfalls"), dict) and obj["pitfalls"].get("documented_artifacts"):
        parts["documented_artifacts"] = obj["pitfalls"]["documented_artifacts"]
    cited = set(public_urls(obj.get("sources", []))) | set(public_urls(obj.get("spec_refs", [])))
    for ref in obj.get("spec_refs", []):
        if isinstance(ref, str) and ref in refs:
            cited.add(refs[ref])
    extensions = obj.get("file_extensions")
    if not extensions and "fields" in parts:
        extensions = parts["fields"].get("file_extensions")
        parts["fields"] = {key: value for key, value in parts["fields"].items() if key != "file_extensions"}
    facts, counts = game_data({**MEDIA_FACTS.get(identifier, {}), **parts})
    result = {"schema": MEDIA, "format_id": identifier, "name": obj.get("name", identifier),
              "category": obj["kind"], "sources": sorted(cited), "facts": facts}
    if extensions:
        result["file_extensions"] = extensions
    counts["annotations"] += len(obj.keys() - {"schema", "id", "name", "kind", "file_extensions",
                                                 "spec_refs", "sources", "fields", "time_base"})
    return result, counts


def compact_tool_catalog(obj):
    require(obj.get("schema") == "said.research.tools.v1" and isinstance(obj.get("topic"), str)
            and isinstance(obj.get("items"), list), "unknown image research schema")
    tools = []
    counts = Counter()
    for row in obj["items"]:
        require(isinstance(row, dict), "invalid image tool record")
        urls = sorted(set(public_urls(row.get("sources", []))))
        if row.get("evidence") != "source_backed" or not urls:
            counts["entries without supported facts"] += 1
            continue
        fields = {key: row[key] for key in ("id", "name", "category", "local_runnable", "inputs", "outputs")
                  if key in row and row[key] is not None}
        fields, dropped = game_data(fields)
        counts.update(dropped)
        counts["annotations"] += len(row.keys() - fields.keys() - {"sources", "evidence"})
        tools.append((fields, urls))
    require(tools, "image catalog has no sourced tool facts")
    sources = sorted({url for _, urls in tools for url in urls})
    indexes = {url: index for index, url in enumerate(sources)}
    for fields, urls in tools:
        fields["source_indexes"] = [indexes[url] for url in urls]
    topic = obj["topic"]
    return {"schema": MEDIA, "format_id": "image-" + topic, "name": topic.replace("-", " ").capitalize(),
            "category": "image_localization_tools", "sources": sources,
            "facts": {"tools": [row for row, _ in tools]}}, counts


def bible_path(path):
    parts = PurePosixPath(path).parts
    if "bibles" in parts:
        offset = parts.index("bibles")
        if len(parts) >= offset + 3 and parts[-1].endswith(".json"):
            return "/".join(parts[offset:])
    return None
