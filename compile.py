#!/usr/bin/env python3
import argparse
import logging
import sys

from src.compile_longform import compile_episodes
from src.config import Settings


def main():
    parser = argparse.ArgumentParser(description="Build a landscape compilation from distinct local episodes")
    parser.add_argument("--count", type=int, default=8)
    parser.add_argument("--include-mock", action="store_true")
    parser.add_argument("--theme", default="", help="Filter episode topics by this phrase")
    parser.add_argument("--output-root", help="Directory containing history.db")
    parser.add_argument("--destination", help="Output MP4 path")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        print(compile_episodes(Settings.load(args.output_root), args.count, args.include_mock, args.theme, args.destination))
        return 0
    except Exception as error:
        print(f"Compilation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
