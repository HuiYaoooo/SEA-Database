"""Validate manifests or reviewed extracts. Connect only on --trial or --apply."""
import argparse
import csv
import os
from decimal import Decimal
from pathlib import Path, PurePosixPath
from catalog import HEADER, SHA

TREATMENT = ("sha256", "source_record", "country", "year", "material",
             "technology", "basis", "amount", "amount_unit", "total",
             "total_unit", "evidence", "scope", "reviewed")
CLEAN = TREATMENT[:7] + ("amount_t", "total_t", "evidence")
COUNTRIES = set("BRN KHM IDN LAO MYS MMR PHL SGP THA VNM".split())
PROCESS = set("landfill sanitary_landfill incineration open_burning recycling "
              "composting anaerobic_digestion other".split())
FACTORS = {name: Decimal(value) for name, value in
           {"kg/year": "0.001", "t/year": "1", "kt/year": "1000", "Mt/year": "1000000"}.items()}


def tonnes(value, unit):
    if unit not in FACTORS:
        raise ValueError(f"unrecognized annual mass unit {unit!r}")
    n = Decimal(value)
    if not n.is_finite() or n < 0:
        raise ValueError("invalid mass")
    return n * FACTORS[unit]


def clean_treatment(row):
    if row["reviewed"] != "yes" or row["scope"] != "national":
        raise ValueError("requires reviewed national evidence")
    if row["evidence"] not in ("measured", "reported"):
        raise ValueError("estimates and assumptions must remain separate")
    if row["country"] not in COUNTRIES or not 1900 <= int(row["year"]) <= 2100:
        raise ValueError("invalid geography or year")
    if row["technology"] not in PROCESS or row["basis"] not in ("generated", "collected", "treated"):
        raise ValueError("invalid treatment or denominator")
    a = tonnes(row["amount"], row["amount_unit"])
    b = tonnes(row["total"], row["total_unit"])
    if not 0 <= a <= b or b == 0:
        raise ValueError("inconsistent treatment quantities")
    return (row["sha256"], row["source_record"], row["country"], int(row["year"]),
            row["material"], row["technology"], row["basis"], a, b, row["evidence"])


def clean_catalog(row):
    path = PurePosixPath(row["local_path"])
    h = row["sha256"]
    if path.is_absolute() or ".." in path.parts or not path.name or int(row["size_bytes"]) < 0:
        raise ValueError("invalid relative location or size")
    if row["object_key"] != f"raw/{h[:2]}/{h}":
        raise ValueError("inconsistent object key")
    return tuple(row[k] or None for k in HEADER)


def prepare(kind, path):
    specs = {"catalog": (HEADER, clean_catalog, 1),
             "treatment": (TREATMENT, clean_treatment, 7)}
    fields, transform, key_length = specs[kind]
    seen = {}
    optional = {"source_path", "source_title", "source_urls", "source_review"}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError("expected CSV header: " + ",".join(fields))
        for row in reader:
            try:
                if None in row or any(v is None or "\x00" in v or (
                        not v.strip() and k not in optional) for k, v in row.items()):
                    raise ValueError("malformed or incomplete row")
                if not SHA.fullmatch(row["sha256"]):
                    raise ValueError("invalid SHA-256")
                values = transform(row)
                key = values[:key_length]
                if key in seen and seen[key] != values:
                    raise ValueError("conflicting duplicate")
                seen[key] = values
            except (ValueError, ArithmeticError) as exc:
                raise ValueError(f"line {reader.line_num}: {exc}") from exc
    if not seen:
        raise ValueError("no records")
    return list(seen.values())


TABLES = {
    "catalog": ("sea.catalog", HEADER),
    "treatment": ("sea.treatment", CLEAN),
    "treatment_estimate": ("sea.treatment_estimate", CLEAN[:7] + ("model", "share")),
    "trade": ("sea.trade", tuple(
        "sha256 source_record year reporter partner flow hs net_kg classification net_estimated is_reported is_aggregate".split())),
    "facility_report": ("sea.facility_report", tuple(
        "sha256 source_record country year period_code province district site_name technology latitude longitude status_code review_flags".split()))
}


def insert_group(cur, kind, rows):
    # All identifiers derive from constants. Values go through the COPY protocol.
    table, header = TABLES[kind]
    columns = ", ".join(header)
    target = "incoming_" + kind
    cur.execute(f"CREATE TEMP TABLE {target} (LIKE {table} INCLUDING CONSTRAINTS) ON COMMIT DROP")
    with cur.copy(f"COPY {target} ({columns}) FROM STDIN") as copy:
        for values in rows:
            copy.write_row(values)
    cur.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {target} ON CONFLICT DO NOTHING")
    added = cur.rowcount
    cur.execute(f"SELECT {columns} FROM {target} EXCEPT SELECT {columns} FROM {table} LIMIT 1")
    if cur.fetchone() is not None:
        raise ValueError(f"{kind}: database contains conflicting records; entire batch rolled back")
    return added


def upload_all(groups, apply):
    import psycopg
    ddl = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf8")
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        with db.transaction(force_rollback=not apply), db.cursor() as cur:
            cur.execute("SET LOCAL lock_timeout = '10s'")
            cur.execute(ddl)
            added = {kind: insert_group(cur, kind, rows) for kind, rows in groups.items()}
    print("committed" if apply else "trial rolled back", added)
    return added


def upload(kind, rows, apply):
    return upload_all({kind: rows}, apply)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("catalog", "treatment"))
    parser.add_argument("csv", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--trial", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    rows = prepare(args.kind, args.csv)
    print(f"{len(rows)} validated unique rows")
    if args.trial or args.apply:
        upload(args.kind, rows, args.apply)


if __name__ == "__main__":
    main()
