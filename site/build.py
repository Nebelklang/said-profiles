"""Build the static SAID dub-mod directory from the local catalog."""

import argparse
from collections import defaultdict
from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
SITE = Path(__file__).resolve().parent
sys.path.insert(0, str(SITE.parent / "tools"))

from compaction import INHERITED, overlay
from dubmod import ENUMS, LIMITS, SCHEMA, validate_dubmod
from repository import (
    ROOT, Invalid, classify, digest, file_snapshot, json_object, require, write_changes, writer_lock,
)

SOURCE = SITE / "src"
DIST = SITE / "dist"
MAX_BYTES = 5_000_000
MANIFEST = "site-manifest.json"
ASSET_TYPES = ("text", "subtitles", "audio_voice", "video_with_audio", "lip_face_data")
REPOSITORY_URL = re.compile(r"https://github\.com/[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def as_object(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def asset_facts(asset):
    asset = as_object(asset)
    facts = []
    for item in (asset, *as_list(asset.get("containers"))):
        item = as_object(item)
        for key in ("format", "container", "middleware", "codec"):
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                facts.append(value)
        facts.extend(path for path in as_list(item.get("paths")) if isinstance(path, str) and path.strip())
    return list(dict.fromkeys(facts))


def technical(profile, inherited):
    assets = as_object(profile.get("assets"))
    resolved = as_object(inherited.get("assets"))
    # Explicit nulls and title-local facts take precedence over generic engine paths.
    engine = as_object(inherited.get("engine")).get("family")
    if not isinstance(engine, str):
        engine = next((p.split(":", 1)[1] for p in profile.get("inherits", []) if p.startswith("engine:")), None)
    if not engine and isinstance(inherited.get("engine"), str):
        engine = inherited["engine"]
    roundtrip = {}
    for key, stages in as_object(profile.get("roundtrip_status")).items():
        roundtrip[key] = {}
        for stage, detail in as_object(stages).items():
            status = detail if isinstance(detail, str) else as_object(detail).get("status")
            if isinstance(status, str) and status:
                roundtrip[key][stage] = status
    return {
        "engine": engine,
        "assets": {key: asset_facts(assets.get(key, resolved.get(key))) for key in ASSET_TYPES},
        "roundtrip": roundtrip,
    }


def store_id(value):
    text = str(value)
    return int(text) if re.fullmatch(r"[1-9][0-9]{0,9}", text) else None


def catalog(root, examples):
    index = json_object((root / "index.json").read_bytes())
    require(index.get("schema") == "said.profiles.index.v2", "unsupported catalog index")
    records, titles, entries = {}, {}, []
    for row in index["profiles"]:
        if row["kind"] not in {"title", "dubmod", "engine", "middleware", "platform"}:
            continue
        path = row["path"]
        kind = row["kind"]
        category = "dubmod" if kind == "dubmod" else "game"
        require(classify(path) == category, f"{path}: unexpected index path")
        require(not path.startswith("community/dubmods/_examples/"), "examples in production index")
        payload = (root / path).read_bytes()
        require(row["size"] == len(payload) and row["sha256"] == digest(payload), f"{path}: rebuild index")
        obj = json_object(payload)
        require(obj.get("kind") == kind, f"{path}: index kind mismatch")
        if kind == "dubmod":
            entries.append((path, obj))
        else:
            records[row["id"]] = obj
            if kind == "title":
                titles[obj["profile_id"]] = obj

    if examples:
        directory = root / "community/dubmods/_examples"
        entries.extend((path.relative_to(root).as_posix(), json_object(path.read_bytes()))
                       for path in sorted(directory.glob("*.json")))

    @lru_cache(maxsize=None)
    def resolve(identifier):
        obj = records[identifier]
        result = {}
        for parent in obj.get("inherits", []):
            result = overlay(result, resolve(parent))
        return overlay(result, {key: value for key, value in obj.items() if key in INHERITED})

    games = {}
    for path, obj in entries:
        folder = validate_dubmod(path, obj, titles)
        title = titles.get(obj.get("title_id"))
        name = title["title"]["display_name"] if title else obj["title"]["name"]
        identity = title["title"] if title else obj["title"]
        steam = store_id(identity.get("steam_appid"))
        if title and not steam:
            markers = as_object(title.get("build_identity")).get("version_markers")
            steam = next((number for marker in as_list(markers) if isinstance(marker, dict)
                          and marker.get("source") == "steam-app-id"
                          and (number := store_id(marker.get("value")))), None)
        if folder not in games:
            games[folder] = dict(key=folder, name=name, steam_appid=steam,
                                 igdb_id=store_id(identity.get("igdb_id")), mods=[])
            if title:
                games[folder]["profile"] = technical(title, resolve("title:" + obj["title_id"]))
        games[folder]["mods"].append(obj)
    return games


class Site:
    def __init__(self, examples):
        repo = json_object((SITE / "config.json").read_bytes()).get("repository_url")
        require(isinstance(repo, str) and REPOSITORY_URL.fullmatch(repo.rstrip("/")),
                "config needs a GitHub repository URL")
        repo = repo.rstrip("/")
        require(repo.rsplit("/", 1)[1] not in {".", ".."}, "invalid GitHub repository name")
        i18n = {lang: json_object((SOURCE / f"i18n/{lang}.json").read_bytes()) for lang in ("de", "en")}
        for lang, words in i18n.items():
            roles = words["enum"]["role"]
            require(set(roles) == set(ENUMS["role"]) and all(isinstance(value, str) and value.strip()
                                                            for value in roles.values()),
                    f"{lang}: incomplete engine role labels")
        self.shell = (SOURCE / "shell.html").read_text(encoding="utf-8")
        self.files = {}
        for name in ("style.css", "app.js", "entry.js"):
            self.add(f"assets/{name}", (SOURCE / name).read_bytes())
        shared = dict(i18n=i18n, enums=ENUMS, limits=LIMITS, schema=SCHEMA, preview=examples,
                      repository=None if repo == "https://github.com/OWNER/REPOSITORY" else repo,
                      games=[], cards=[], mods=[], loaded=0)
        self.add("data/shared.js", "window.SAID=" + json_text(shared) + ";\n")

    def add(self, path, value):
        data = value.encode() if isinstance(value, str) else value
        require(len(data) < MAX_BYTES, f"{path}: exceeds static file size limit")
        self.files[path] = data
        return path

    def shards(self, stem, target, records):
        paths, chunk, size = [], [], 0
        prefix = f"SAID.{target}=SAID.{target}.concat(["
        suffix = "]);SAID.loaded++;\n"
        limit = MAX_BYTES - len(prefix) - len(suffix) - 1

        def emit():
            paths.append(self.add(f"data/{stem}-{len(paths)}.js", prefix + ",".join(chunk) + suffix))

        for record in records:
            text = json_text(record)
            length = len(text.encode()) + 1
            require(length <= limit, f"{stem}: single record exceeds shard size")
            if size + length > limit:
                emit()
                chunk, size = [], 0
            chunk.append(text)
            size += length
        if chunk:
            emit()
        return paths

    def page(self, name, page, title, payload, scripts=()):
        base = "../" * name.count("/")
        key = name.split("/")[1] if page == "game" else page
        init = self.add(f"data/page-{page}-{key}.js",
                        "Object.assign(SAID," + json_text({**payload, "expected": len(scripts)}) + ");\n")
        sources = ["data/shared.js", init, *scripts]
        if page == "entry":
            sources.append("assets/entry.js")
        sources.append("assets/app.js")
        tags = "\n  ".join(f'<script defer src="{base}{path}"></script>' for path in sources)
        tokens = {"ROOT": base, "TITLE": escape(title), "PAGE": page, "SCRIPTS": tags}
        self.add(name, re.sub(r"@@([A-Z]+)@@", lambda match: tokens[match[1]], self.shell))

    def publish(self, output):
        output.mkdir(exist_ok=True)
        with writer_lock(output):
            previous = file_snapshot(output)
            if previous:
                require(MANIFEST in previous, "output directory contains unrelated files")
                owned = json_object(previous[MANIFEST]).get("files", [])
                require(isinstance(owned, list) and all(isinstance(name, str) for name in owned)
                        and set(previous) <= {MANIFEST, *owned}, "output directory contains unrelated files")
            stale = previous.keys() - self.files.keys() - {MANIFEST}
            manifest = self.add(MANIFEST, json_text({"files": sorted(self.files.keys() - {MANIFEST})}) + "\n")
            payloads = {name: data for name, data in self.files.items() if name != manifest}
            # Register both generations before replacing files so an interrupted build can be retried.
            pending = (json_text({"files": sorted(payloads.keys() | stale)}) + "\n").encode()
            write_changes(output, {manifest: pending}, previous)
            write_changes(output, payloads, previous)
            for name in sorted(stale):
                path = output / name
                path.unlink()
                for parent in path.parents:
                    if parent == output or any(parent.iterdir()):
                        break
                    parent.rmdir()
            write_changes(output, {manifest: self.files[manifest]}, {manifest: pending})


def make_site(root, examples=False):
    games = catalog(root, examples)
    site = Site(examples)
    grid, cards = [], []
    for key, game in sorted(games.items()):
        meta = {field: value for field, value in game.items() if field != "mods"}
        rows = site.shards("game-" + key, "mods", game["mods"])
        site.page(f"games/{key}/index.html", "game", "SAID · " + game["name"], {"game": meta}, rows)
        card = {field: value for field, value in meta.items() if field != "profile"}
        cards.extend({
            "game": key,
            **{field: mod[field] for field in ("id", "mod_type", "target_locale", "rating", "status")},
            "made_with_said": mod["made_with_said"]["bool"],
            "author": mod["author"]["handle"],
            "engines": sorted({engine["name"] for engine in mod["engines"]}, key=lambda name: (name.casefold(), name)),
        } for mod in game["mods"])
        grid.append(card)
    shards = site.shards("grid", "games", grid) + site.shards("cards", "cards", cards)
    site.page("index.html", "grid", "SAID · Verzeichnis", {}, shards)
    site.page("entry/index.html", "entry", "SAID · Mod eintragen", {})
    return site, len(games)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, default=DIST)
    parser.add_argument("--examples", action="store_true", help="include fictional examples in a separate local preview")
    args = parser.parse_args()
    output = args.output.resolve()
    try:
        require(args.output.absolute() == output and (output == DIST or not output.is_relative_to(ROOT)),
                "use site/dist or a separate, canonical output directory outside the repository")
        require(not args.examples or output != DIST, "examples require a separate --output")
        site, games = make_site(args.root.resolve(strict=True), args.examples)
        site.publish(output)
    except (Invalid, OSError, UnicodeError, KeyError, TypeError, RecursionError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    print(f"Built {games} games, {len(site.files)} files, max {max(map(len, site.files.values())):,} bytes.")


if __name__ == "__main__":
    main()
