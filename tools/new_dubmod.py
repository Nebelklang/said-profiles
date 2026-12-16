"""Write a compact dub-mod entry using the catalog's validation rules."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dubmod import ENUMS, PREFIX, SCHEMA, slug
from repository import ROOT, Invalid, file_snapshot, make_catalog, require, write_changes, writer_lock
from validate import add_privacy_options, read_privacy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_privacy_options(parser)
    parser.add_argument("--root", type=Path, default=ROOT)
    title = parser.add_mutually_exclusive_group(required=True)
    title.add_argument("--title-id")
    title.add_argument("--title-name")
    parser.add_argument("--folder", help="local folder slug for an unregistered title")
    parser.add_argument("--igdb-id", type=int)
    parser.add_argument("--steam-appid", type=int)
    parser.add_argument("--id", required=True, help="mod ID")
    parser.add_argument("--edition")
    parser.add_argument("--build")
    parser.add_argument("--target-locale", default="de-DE")
    parser.add_argument("--source-locale", required=True)
    parser.add_argument("--author", required=True, help="public handle")
    parser.add_argument("--author-url")
    parser.add_argument("--mod-type", choices=ENUMS["mod_type"], required=True)
    parser.add_argument("--engine", metavar="VALUE", action="append", nargs="+", default=[],
                        help="ROLE NAME [VERSION]; repeat to add another engine")
    parser.add_argument("--made-with-said", action="store_true")
    parser.add_argument("--said-version")
    parser.add_argument("--coverage", choices=ENUMS["scope"], default="partial")
    parser.add_argument("--lines-pct", type=float)
    parser.add_argument("--feature", choices=ENUMS["features"], action="append", default=[])
    parser.add_argument("--rating", choices=ENUMS["rating"], default="experimental")
    parser.add_argument("--status", choices=ENUMS["status"], default="wip")
    parser.add_argument("--install", choices=ENUMS["install"], default="manual")
    parser.add_argument("--pack-id")
    parser.add_argument("--link", metavar=("KIND", "URL"), action="append", nargs=2, default=[])
    parser.add_argument("--released")
    parser.add_argument("--updated", default=date.today().isoformat())
    args = parser.parse_args()

    def optional(**values):
        return {key: value for key, value in values.items() if value is not None}

    try:
        require(bool(args.title_id) or args.folder, "--title-name requires --folder")
        require(not args.title_id or all(value is None for value in (args.folder, args.igdb_id, args.steam_appid)),
                "--folder and store IDs apply to --title-name")
        folder = args.title_id or args.folder
        slug(folder, "title folder")
        slug(args.id, "mod ID")
        require(all(2 <= len(engine) <= 3 for engine in args.engine), "--engine expects ROLE NAME [VERSION]")
        record = dict(schema=SCHEMA, kind="dubmod", id=args.id,
                      target_locale=args.target_locale, source_locale=args.source_locale,
                      author=dict(handle=args.author, **optional(url=args.author_url)), mod_type=args.mod_type,
                      engines=[dict(zip(("role", "name", "version"), engine)) for engine in args.engine],
                      made_with_said=dict(bool=args.made_with_said, **optional(version=args.said_version)),
                      coverage=dict(scope=args.coverage, **optional(lines_pct=args.lines_pct)), features=args.feature,
                      rating=args.rating, status=args.status, install=args.install,
                      links=[dict(kind=kind, url=url) for kind, url in args.link], updated=args.updated,
                      **optional(edition=args.edition, build=args.build, pack_id=args.pack_id, released=args.released))
        if args.title_id:
            record["title_id"] = args.title_id
        else:
            record["title"] = dict(name=args.title_name, **optional(igdb_id=args.igdb_id, steam_appid=args.steam_appid))
        path = f"{PREFIX}{folder}/{args.id}.json"
        data = (json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode()
        patterns, allowed = read_privacy(args)
        root = args.root.resolve(strict=True)
        with writer_lock(root):
            files = file_snapshot(root)
            require(path not in files, "entry already exists")
            make_catalog({**files, path: data}, patterns, allowed)
            write_changes(root, {path: data}, files)
    except (ValueError, OSError, UnicodeError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    print(path)


if __name__ == "__main__":
    main()
