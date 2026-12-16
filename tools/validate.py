"""Validate catalog integrity or scan generated site files for private data."""

import argparse
from collections import Counter
from html import unescape
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repository import (
    BIBLE, GENERATED, MEDIA, REGISTER, ROOT, RESEARCH_SCHEMAS, Invalid, blob, check_private,
    file_snapshot, json_object, load_allow, load_patterns,
    manifests, require, verify,
)


def add_privacy_options(parser):
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--patterns", type=Path, help="external private-pattern file")
    mode.add_argument("--structural-only", action="store_true", help="run built-in checks without private patterns")
    parser.add_argument("--allow", type=Path, help="external scoped allowlist")


def read_privacy(args):
    require(not args.allow or args.patterns, "--allow requires --patterns")
    return load_patterns(args.patterns) if args.patterns else (), load_allow(args.allow)


def validate_site_dist(files, patterns, allowed):
    require("index.html" in files and "entry/index.html" in files and "site-manifest.json" in files,
            "incomplete site build")
    names = json_object(files["site-manifest.json"]).get("files")
    require(isinstance(names, list) and all(isinstance(name, str) for name in names)
            and set(names) == files.keys() - {"site-manifest.json"} and len(names) == len(set(names)),
            "site files do not match the site manifest")
    for path, data in files.items():
        require(0 < len(data) < 5_000_000, f"site/dist/{path}: invalid file size")
        text = data.decode("utf-8")
        decoded = None
        if path.endswith(".json"):
            decoded = json_object(data)
        elif path.endswith(".html"):
            decoded = unescape(text)
        elif path.startswith("data/") and path.endswith(".js"):
            match = re.fullmatch(
                r"(?:window\.SAID=(\{.*\});|Object\.assign\(SAID,(\{.*\})\);"
                r"|SAID\.(games|mods|cards)=SAID\.\3\.concat\((\[.*\])\);SAID\.loaded\+\+;)\n", text
            )
            require(match, f"site/dist/{path}: invalid data script")
            obj = match[1] or match[2] or ('{"items":' + match[4] + "}")
            decoded = json_object(obj)
        check_private("site/dist/" + path, data, patterns, decoded, allowed)


def self_test(files, patterns, base, allowed):
    profile = next((name for name in sorted(files) if name.startswith("games/titles/")
                    and name.endswith("/profile.json")), None)
    require(profile is not None, "mutation trials require at least one title")
    private = json_object(files[profile])
    private["mutation_probe"] = chr(90) + chr(58) + chr(92) + "synthetic-root"
    broken = json_object(files[profile])
    broken.setdefault("inherits", []).append("engine:missing-mutation-parent")
    boilerplate = json_object(files[profile])
    boilerplate["mutation_probe"] = "The owner holds permission on file."
    word = "".join(("word", "boundary", "probe"))
    probes = (*patterns, word)
    scopes = {**allowed, word: {"games/titles/**"}}
    check_private(profile, word.upper().encode(), probes, allowed=scopes)
    check_private("README.md", f"prefix{word}suffix".encode(), probes, allowed=scopes)
    check_private(profile, b"The publisher documents the format.", probes, allowed=scopes)
    mutations = [
        (profile, blob(private), "private path or identifier", "private path"),
        (profile, blob(broken), "unresolved inheritance", "broken inheritance"),
        ("synthetic-payload.pkl", bytes((128, 4, 78, 46)), "forbidden file type", "pickle"),
        (profile, blob(boilerplate), "data boilerplate", "boilerplate"),
        ("README.md", word.upper().encode(), "private pattern", "word outside allowed scope"),
    ]
    for folder, schema, label, expected in (
        ("bibles/", BIBLE, "Bible", "Bible entry needs source"),
        ("locales/", REGISTER, "register", "register entry needs source"),
        ("media/", MEDIA, "media format", "media format needs source URLs"),
    ):
        for path, data in sorted(files.items()):
            if not (path.startswith(folder) and path.endswith(".json")):
                continue
            row = json_object(data)
            if row.get("schema") != schema:
                continue
            if schema == MEDIA:
                row["sources"] = []
            elif row.get("entries"):
                row["entries"][0].pop("source", None)
            else:
                continue
            mutations.append((path, blob(row), expected, f"{label} without source"))
            break

    path = "community/dubmods/synthetic-mutation-title/mutation-example.json"
    good = {
        "schema": "said.dubmod.v1", "kind": "dubmod", "id": "mutation-example", "title": {"name": "Synthetic Game"},
        "target_locale": "de-DE", "source_locale": "en", "author": {"handle": "Synthetic Crew"},
        "mod_type": "tts", "engines": [], "made_with_said": {"bool": False}, "coverage": {"scope": "partial"},
        "features": [], "rating": "experimental", "status": "wip", "install": "manual", "links": [],
        "updated": "2026-01-01",
    }
    require(path not in files, "mutation fixture path already exists")
    # The real catalogue was verified above. Keep synthetic additions separate:
    # mixing them into the reviewed index would invalidate its privacy approval.
    source = {name: data for name, data in files.items() if name.startswith("community/dubmods/_examples/")}
    index_files, index = manifests({**source, path: blob(good)}, patterns, allowed)
    require(any(row["kind"] == "dubmod" and row["path"] == path for row in index["profiles"]),
            "valid dubmod was not indexed")
    require(not any("/_examples/" in row["path"] for row in index["profiles"]), "examples appeared in the index")
    verify({**source, path: blob(good), **index_files}, patterns, allowed)
    print("PASS fixture: valid dubmod indexed, examples excluded")
    missing_title = {key: value for key, value in good.items() if key != "title"}
    mutations.extend([
        (path, blob(dict(good, mod_type="unknown")), "unknown mod_type enum", "dubmod unknown enum"),
        (path, blob(missing_title), "title reference or title object is required", "dubmod missing title"),
        (path, blob(dict(missing_title, title_id="missing-mutation-title")), "unresolved dubmod title",
         "dubmod unresolved title ID"),
        (path, blob(dict(good, author={"handle": word.upper()})), "private pattern", "dubmod private pattern"),
        (path, blob(dict(good, author={"handle": "The owner holds permission on file."})), "data boilerplate",
         "dubmod boilerplate"),
    ])
    example_path = "community/dubmods/_examples/mutation-example.json"
    real_title = Path(profile).parent.name
    mutations.append((example_path, blob(dict(missing_title, title_id=real_title)),
                      "preview examples require a fictional title", "preview with catalog title"))

    sample_data = {
        "pronunciation": ("locales/en-US/pronunciation/synthetic-reading.json",
                          {"id": "synthetic-reading", "locale": "en-US"}, {"spoken": "example"}),
        "model_registry": ("models/asr/synthetic-model.json",
                           {"id": "synthetic-model", "family": "asr"}, {"languages": ["en-US"]}),
        "locale_research": ("locales/_shared/synthetic-formatting.json",
                            {"id": "synthetic-formatting"}, {"decimal_separator": "."}),
    }
    fixtures = {}
    for kind, (sample_path, identity, facts) in sample_data.items():
        require(sample_path not in files, f"mutation fixture path already exists: {sample_path}")
        entry = {"id": "sample", "facts": facts, "source": {"url": "https://example.org/spec"},
                 "evidence": "source_backed"}
        sample = {"schema": RESEARCH_SCHEMAS[kind], **identity, "entries": [entry]}
        fixtures[sample_path] = blob(sample)
        entry.pop("source")
        mutations.append((sample_path, blob(sample), f"{kind} entry needs source", f"{kind} without source"))
    fixture_index, catalog = manifests({**source, **fixtures}, patterns, allowed)
    require(sample_data.keys() <= {row["kind"] for row in catalog["profiles"]}, "missing research fixture records")
    verify({**source, **fixtures, **fixture_index}, patterns, allowed)
    print("PASS fixture: pronunciation, model registry and locale research indexed")

    def reject(snapshot, expected, label):
        try:
            verify(snapshot, probes, scopes)
        except Invalid as error:
            require(expected in str(error), f"mutation {label} failed for the wrong reason: {error}")
            print(f"PASS mutation: {label} rejected")
        else:
            raise Invalid(f"mutation {label} was accepted")

    if base is None:
        for path, data, expected, label in mutations:
            reject({**files, path: data}, expected, label)
        return
    with TemporaryDirectory(prefix="profile-mutations-", dir=base) as directory:
        root = Path(directory)
        for path, data in files.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        verify(file_snapshot(root), patterns, allowed)
        for path, data, expected, label in mutations:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            reject(file_snapshot(root), expected, label)
            if path in files:
                target.write_bytes(files[path])
            else:
                target.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_privacy_options(parser)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--site-dist", type=Path, help="scan the generated site instead of catalog manifests")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--draft", action="store_true",
                        help="check proposed sources in memory without verifying or writing manifests")
    parser.add_argument("--scratch", type=Path, help="existing output directory for optional filesystem mutation trials")
    args = parser.parse_args()
    try:
        require(not args.draft or not (args.site_dist or args.scratch or args.self_test),
                "--draft cannot run site or mutation checks")
        patterns, allowed = read_privacy(args)
        if args.site_dist:
            require(not args.self_test and not args.scratch, "--site-dist cannot run catalog mutation trials")
            files = file_snapshot(args.site_dist.resolve(strict=True))
            validate_site_dist(files, patterns, allowed)
            print(f"PASS: {len(files)} site files, {len(patterns)} external patterns.")
            return
        files = file_snapshot(args.root.resolve(strict=True))
        if args.draft:
            sources = {path: data for path, data in files.items() if path not in GENERATED}
            _, catalog = manifests(sources, patterns, allowed)
            print(f"DRAFT PASS: {len(catalog['profiles'])} indexed records, "
                  f"{len(patterns)} external patterns. Manifests not verified or written.")
            return
        catalog = verify(files, patterns, allowed)
        if args.self_test:
            self_test(files, patterns, args.scratch, allowed)
    except (Invalid, OSError, UnicodeError, RecursionError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    counts = Counter(record["kind"] for record in catalog["profiles"])
    print(f"PASS: {len(files)} files, {len(catalog['profiles'])} indexed records, "
          f"{len(patterns)} external patterns, matching SHA-256 manifest.")
    print("Records: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))


if __name__ == "__main__":
    main()
