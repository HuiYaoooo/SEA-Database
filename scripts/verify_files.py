"""Privately check the classified directory against an existing catalog, read-only."""
import argparse
import csv
import hashlib
from collections import Counter
from pathlib import Path
from ingest import prepare


def check(root, name, size, digest):
    try:
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            return "invalid_path"
        if path.stat().st_size != int(size):
            return "size_mismatch"
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        return "verified" if actual == digest else "digest_mismatch"
    except FileNotFoundError:
        return "missing"
    except (OSError, RuntimeError):
        return "unreadable"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if not root.is_dir() or args.output.resolve().is_relative_to(root):
        parser.error("Choose a directory root and an output outside it")
    rows = prepare("catalog", args.catalog)
    results = Counter()
    with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sha256", "local_path", "size_bytes", "file_status"])
        for digest, name, size, *_ in rows:
            status = check(root, name, size, digest)
            results[status] += 1
            writer.writerow([digest, name, size, status])
    print(dict(results))
    if results["verified"] != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
