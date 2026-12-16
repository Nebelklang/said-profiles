"""Schema and structural checks for compact dub-mod entries."""

from datetime import date
import re
from urllib.parse import urlsplit

from repository import ID, LANGUAGE_TAG, require

SCHEMA = "said.dubmod.v1"
PREFIX = "community/dubmods/"
EXAMPLES = "_examples"
ENUMS = {
    "mod_type": ("tts", "voice_conversion", "hybrid", "human", "subtitles_only", "text_only"),
    "role": ("tts", "vc", "asr", "translation", "lipsync"),
    "scope": ("all", "story", "cutscenes", "partial"),
    "features": ("lipsync_checked", "original_nonverbals_kept", "subtitles_updated", "ui_text", "textures"),
    "rating": ("perfect", "well", "ok", "poor", "experimental"),
    "status": ("released", "wip", "planned", "abandoned"),
    "install": ("said_pack", "manual", "mod_manager"),
    "link": ("download", "video", "page"),
}
LIMITS = dict(slug=80, short=120, name=160, url=2048, engines=20, links=20, localeLength=40,
              id=ID.pattern, locale=LANGUAGE_TAG.pattern, urlPattern=r"https?://[^\s\\]+")
REQUIRED = (
    "schema", "kind", "id", "target_locale", "source_locale", "author", "mod_type", "engines",
    "made_with_said", "coverage", "features", "rating", "status", "install", "links", "updated",
)
OPTIONAL = ("title_id", "title", "edition", "build", "pack_id", "released")


def fields(obj, required, optional=()):
    require(isinstance(obj, dict), "expected an object")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    require(not missing, "missing fields: " + ", ".join(sorted(missing)))
    require(not extra, "unknown fields: " + ", ".join(sorted(extra)))
    return obj


def short(value, key, limit=LIMITS["short"]):
    require(isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()
            and value.isprintable(), f"invalid {key}")


def slug(value, key):
    require(isinstance(value, str) and len(value) <= LIMITS["slug"] and ID.fullmatch(value), f"invalid {key}")


def enum(value, key):
    require(value in ENUMS[key], f"unknown {key} enum")


def url(value):
    short(value, "URL", LIMITS["url"])
    require(re.fullmatch(LIMITS["urlPattern"], value), "invalid HTTP(S) URL")
    try:
        split = urlsplit(value)
        valid = split.hostname and split.username is None and split.password is None
        split.port
    except ValueError:
        valid = False
    require(valid, "invalid HTTP(S) URL")


def iso_date(value, key):
    require(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value), f"invalid {key} date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        require(False, f"invalid {key} date")


def rows(value, key):
    require(isinstance(value, list) and len(value) <= LIMITS[key], f"invalid {key} list")
    return value


def validate_dubmod(path, obj, titles):
    fields(obj, REQUIRED, OPTIONAL)
    require(obj["schema"] == SCHEMA and obj["kind"] == "dubmod", "unknown dubmod schema or kind")
    identifier = obj["id"]
    slug(identifier, "mod ID")
    folder, filename = path.removeprefix(PREFIX).split("/")
    require(filename == identifier + ".json", "dubmod path does not match ID")
    require(("title_id" in obj) != ("title" in obj), "exactly one title reference or title object is required")
    if folder == EXAMPLES:
        require("title" in obj, "preview examples require a fictional title")
        title = fields(obj.get("title"), ("name",))
        require(isinstance(title["name"], str) and title["name"].endswith(" (fictional game)"),
                "preview examples require a fictional title")
    if "title_id" in obj:
        title_id = obj["title_id"]
        slug(title_id, "title ID")
        require(title_id in titles, "unresolved dubmod title")
        require(folder == title_id, "dubmod path does not match title ID")
        folder = title_id
    else:
        title = fields(obj["title"], ("name",), ("igdb_id", "steam_appid"))
        short(title["name"], "title name", LIMITS["name"])
        for key in ("igdb_id", "steam_appid"):
            if key in title:
                require(type(title[key]) is int and 0 < title[key] < 10**10, f"invalid {key}")
        if folder == EXAMPLES:
            folder = identifier
        slug(folder, "title folder")
        require(folder not in titles, "registered title folder requires title_id")
    for key in ("edition", "build"):
        if key in obj:
            short(obj[key], key)
    for key in ("target_locale", "source_locale"):
        short(obj[key], key, LIMITS["localeLength"])
        require(LANGUAGE_TAG.fullmatch(obj[key]), f"invalid {key} tag")
    author = fields(obj["author"], ("handle",), ("url",))
    short(author["handle"], "author handle")
    if "url" in author:
        url(author["url"])
    for key in ("mod_type", "rating", "status", "install"):
        enum(obj[key], key)
    for engine in rows(obj["engines"], "engines"):
        fields(engine, ("role", "name"), ("version",))
        enum(engine["role"], "role")
        short(engine["name"], "engine name")
        if "version" in engine:
            short(engine["version"], "engine version")
    made = fields(obj["made_with_said"], ("bool",), ("version",))
    require(type(made["bool"]) is bool, "made_with_said.bool must be a boolean")
    if "version" in made:
        require(made["bool"], "SAID version requires made_with_said.bool")
        short(made["version"], "SAID version")
    coverage = fields(obj["coverage"], ("scope",), ("lines_pct",))
    enum(coverage["scope"], "scope")
    if "lines_pct" in coverage:
        percent = coverage["lines_pct"]
        require(type(percent) in (float, int) and 0 <= percent <= 100, "lines_pct must be between 0 and 100")
    features = obj["features"]
    require(isinstance(features, list), "invalid features list")
    for feature in features:
        enum(feature, "features")
    require(len(features) == len(set(features)), "duplicate feature")
    if "pack_id" in obj:
        require(obj["install"] == "said_pack", "pack_id requires said_pack")
        slug(obj["pack_id"], "pack ID")
    for row in rows(obj["links"], "links"):
        fields(row, ("kind", "url"))
        enum(row["kind"], "link")
        url(row["url"])
    updated = iso_date(obj["updated"], "updated")
    if "released" in obj:
        require(iso_date(obj["released"], "released") <= updated, "released date is after updated date")
    return folder
