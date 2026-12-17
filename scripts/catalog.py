"""Build a private catalog from the classified file index and optional upload ledger."""
import argparse
import csv
import hashlib
import re
from pathlib import Path, PurePosixPath

HEADER = ("sha256", "local_path", "size_bytes", "format", "category", "region",
          "topic", "year_label", "source_path", "source_title", "source_urls",
          "source_review", "object_key")
SHA = re.compile(r"[a-f0-9]{64}")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def source_urls(value):
    found = re.findall(r"https?://[^\s；|，、]+", value or "")
    return " ".join(dict.fromkeys(u for u in found if not re.search(
        r"(?i)([?&](?:access_token|token|key|api_key|signature|x-amz-signature|password)=|^https?://[^/]*@)", u)))


def build(index, ledger=None, root=None):
    urls = {}
    if ledger:
        for record in read_csv(ledger):
            digest = record["本地SHA256"].strip().lower()
            urls[digest] = source_urls(urls.get(digest, "") + " " + record["来源页面"])
    seen = set()
    for entry in read_csv(index):
        digest = entry["SHA256"].strip().lower()
        path = PurePosixPath(entry["新副本相对路径"])
        if not SHA.fullmatch(digest) or digest in seen:
            raise ValueError(f"Invalid or duplicate SHA-256 at {path}")
        if path.is_absolute() or ".." in path.parts or not path.name:
            raise ValueError(f"Invalid local path: {path}")
        seen.add(digest)
        size = int(entry["字节数"])
        if root:
            original = (root / path).resolve(strict=True)
            if not original.is_relative_to(root.resolve()) or original.stat().st_size != size:
                raise ValueError(f"File location or size mismatch: {path}")
            with original.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"SHA-256 mismatch: {path}")
        yield (digest, str(path), size, path.suffix[1:].lower() or "unknown",
               entry["一级类别"], entry["国家或区域"], entry["三级数据或政策类型"],
               entry["识别年份"], entry["原文件相对Documents路径"], entry["官方标题"],
               urls.get(digest, ""), entry["来源台账筛选状态"],
               f"raw/{digest[:2]}/{digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--verify-root", type=Path,
                        help="Check all physical files under this classified directory")
    args = parser.parse_args()
    rows = list(build(args.index, args.ledger, args.verify_root))
    if not rows:
        raise ValueError("Empty catalog")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        writer.writerows(rows)
    print(f"{len(rows)} files, {sum(r[2] for r in rows)} bytes, "
          f"{sum(bool(r[10]) for r in rows)} with source URLs")


if __name__ == "__main__":
    main()
