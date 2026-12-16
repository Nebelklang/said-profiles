"""Rebuild the deterministic catalog and checksum manifest."""

import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from repository import (
    GENERATED, ROOT, Invalid, file_snapshot, load_allow, load_patterns, manifests, write_changes, writer_lock,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patterns", type=Path, required=True, help="external private-pattern file")
    parser.add_argument("--allow", type=Path, help="external scoped allowlist")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        with writer_lock(root):
            current = file_snapshot(root)
            files = {path: data for path, data in current.items() if path not in GENERATED}
            generated, catalog = manifests(files, load_patterns(args.patterns), load_allow(args.allow))
            write_changes(root, generated, current)
    except (Invalid, OSError, UnicodeError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    print(f"Indexed {len(catalog['profiles'])} records and hashed {len(files) + 1} files.")


if __name__ == "__main__":
    main()
