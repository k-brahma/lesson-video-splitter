"""
MP3 title tagger CLI tool.

Sets the ID3 title tag of each MP3 file in a directory
to its filename (without extension).

Usage:
    python -m mp3_renamer /path/to/mp3dir
    python -m mp3_renamer /path/to/mp3dir --dry-run
"""

import argparse
import logging
import sys
from pathlib import Path

from mp3_renamer.mp3_tagger import update_mp3_tags

logger = logging.getLogger(__name__)


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Set MP3 title tags from filenames."
    )
    parser.add_argument("directory", help="Directory containing MP3 files")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would be done without making changes"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose logging"
    )
    return parser.parse_args(argv)


def set_titles_from_filenames(directory: Path, dry_run: bool = False) -> tuple[int, int]:
    """Set MP3 title tags from filenames.

    Returns:
        (success_count, fail_count)
    """
    mp3_files = sorted(directory.glob("*.mp3"))

    if not mp3_files:
        print(f"No MP3 files found in: {directory}")
        return 0, 0

    print(f"Found {len(mp3_files)} MP3 file(s) in: {directory}")

    success = 0
    fail = 0

    for mp3_path in mp3_files:
        title = mp3_path.stem

        if dry_run:
            print(f"  [dry-run] {mp3_path.name} -> title: \"{title}\"")
            success += 1
            continue

        ok = update_mp3_tags(str(mp3_path), {"title": title})
        if ok:
            print(f"  OK: {mp3_path.name} -> title: \"{title}\"")
            success += 1
        else:
            print(f"  FAIL: {mp3_path.name}", file=sys.stderr)
            fail += 1

    return success, fail


def main(argv=None) -> None:
    args = parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    directory = Path(args.directory)
    if not directory.is_dir():
        print(f"Error: Not a directory: {directory}", file=sys.stderr)
        sys.exit(1)

    success, fail = set_titles_from_filenames(directory, dry_run=args.dry_run)

    prefix = "[dry-run] " if args.dry_run else ""
    print(f"\n{prefix}Done: {success} succeeded, {fail} failed")

    if fail > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
