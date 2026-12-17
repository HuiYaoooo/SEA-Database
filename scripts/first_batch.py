"""Reproduce the reviewed source mappings from a private, version-pinned manifest."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from ingest import COUNTRIES, TABLES, prepare, tonnes, upload_all

WM_COUNTRIES = dict(zip(("Brunei Darussalam", "Cambodia", "Indonesia", "Lao PDR",
                         "Malaysia", "Myanmar", "Philippines", "Singapore",
                         "Thailand", "Viet Nam"), "BRN KHM IDN LAO MYS MMR PHL SGP THA VNM".split()))
WM_MAP = {"Open Dump Landfill": "open_dump", "Controlled Landfill": "controlled_landfill",
          "Sanitary Landfill": "sanitary_landfill", "Open Air Burning": "open_burning",
          "MSWI Incineration": "incineration", "Composting": "composting", "Recycling": "recycling"}
MODEL = "10.1038/s41893-025-01607-8"
HS6 = {"391510", "391520", "391530", "391590"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(n):
    value = Decimal(str(n))
    require(value.is_finite(), "non-finite value")
    return value


def xlsx(path, sheet):
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(book[sheet].values)
    finally:
        book.close()


def split_shares(values):
    require(len(values) == 7 and all(v is not None for v in values), "incomplete seven-way split")
    shares = [number(v) / 100 for v in values]
    require(min(shares) >= 0 and sum(shares) == 1, "invalid percentage distribution")
    return shares


def wm(path, digest, issues):
    sheet = "Country MSW Data 2"
    rows = xlsx(path, sheet)
    require(rows[1][12:20] == (*WM_MAP, "Total"), "WM header changed")
    seen = set()
    for i, row in enumerate(rows[2:], 3):
        country = WM_COUNTRIES.get(row[0])
        if not country:
            continue
        require(country not in seen and row[19] == 100, f"WM total or duplicate at row {i}")
        seen.add(country)
        for col, tech, fraction in zip("MNOPQRS", WM_MAP.values(), split_shares(row[12:19])):
            yield digest, f"{sheet}!{col}{i}", country, 2020, "msw", tech, "generated", MODEL, fraction
    require(seen == COUNTRIES, "missing WM country")


def thai(path, digest, issues):
    import xlrd
    from xlrd.formula import cellname
    s = xlrd.open_workbook(str(path)).sheet_by_name("R3")
    cell = s.cell_value
    require(cell(2, 3) == "Thailand" and "Municipal Waste" in cell(5, 2), "unexpected R3")
    lines = {8: ("generated", "municipal waste generated"), 15: ("recycling", "recycling"),
             16: ("composting", "composting"), 17: ("incineration", "incineration"),
             19: ("landfill", "landfilling"), 21: ("other", "other,")}
    for row, (_, text) in lines.items():
        require(text in cell(row, 3).lower() and cell(row, 4) == "1000 t"
                and cell(row, 2) == row - 7, f"R3 layout or units at row {row+1}")
    years = set()
    for col in range(29, 48, 2):
        year = int(cell(7, col))
        require(year not in years and 2014 <= year <= 2023, "unexpected R3 year")
        years.add(year)
        total = tonnes(str(cell(8, col)), "kt/year")
        require(total > 0, "absent denominator")
        subtotal = 0
        for row, (tech, _) in lines.items():
            if tech == "generated":
                continue
            locator = f"R3!{cellname(row, col)}/{cellname(8, col)}"
            if cell(row, col) == "":
                issues.append((digest, locator, "missing_amount", year, tech))
                continue
            amount = tonnes(str(cell(row, col)), "kt/year")
            subtotal += amount
            require(subtotal <= total, f"R3 exceeds generated amount at {year}")
            yield digest, locator, "THA", year, "msw", tech, "generated", amount, total, "reported"


def flag(value):
    require(value in ("true", "false"), "invalid source flag")
    return value == "true"


def trade_reason(row, codes):
    if row["partner2Code"] != "0":
        return "second_partner_detail"
    if row["partnerISO"] == "W00":
        return "world_total"
    if row["partnerISO"] not in codes:
        return "special_partner"
    if row["partnerISO"] == row["reporterISO"]:
        return "self_partner"
    if not row["netWgt"]:
        return "missing_net_weight"
    return None


def trade(path, digest, issues):
    import pycountry
    codes = {c.alpha_3 for c in pycountry.countries}
    expected = dict(typeCode="C", freqCode="A", flowCode="M", customsCode="C00",
                    mosCode="0", motCode="0", classificationSearchCode="HS", aggrLevel="6",
                    isLeaf="true", isOriginalClassification="true")
    keys = set()
    with path.open(encoding="latin-1", newline="") as stream:
        reader = csv.DictReader(stream)
        require(len(reader.fieldnames) == len(set(reader.fieldnames)), "duplicate Comtrade header")
        for record in reader:
            locator = f"CSV!{reader.line_num}"
            require(not any(record.pop(None, [])) and None not in record.values(), locator)
            r = {k: v.strip() for k, v in record.items()}
            year = int(r["refYear"])
            importer, partner, hs = r["reporterISO"], r["partnerISO"], r["cmdCode"]
            require(all(r[k] == v for k, v in expected.items()) and importer in COUNTRIES
                    and hs in HS6 and 2014 <= year <= 2024 and str(year) == r["period"]
                    and ((r["partner2Code"] == "0") == (r["partner2ISO"] == "W00"))
                    and ((r["partnerCode"] == "0") == (partner == "W00"))
                    and r["classificationCode"] in ("H2", "H4", "H5", "H6"), locator)
            reason = trade_reason(r, codes)
            if reason:
                issues.append((digest, locator, reason, year,
                               f"{importer}/{partner}/{r['partner2ISO']}/{hs}"))
                continue
            kg = number(r["netWgt"])
            key = year, importer, partner, hs
            require(kg >= 0 and key not in keys, f"invalid mass or repeated bilateral key {locator}")
            keys.add(key)
            yield (digest, locator, year, importer, partner, "import", hs, kg,
                   r["classificationCode"], flag(r["isNetWgtEstimated"]),
                   flag(r["isReported"]), flag(r["isAggregate"]))


def idn(path, digest, issues):
    rows = xlsx(path, "Data")
    fields = {0: "tahun", 1: "periode", 2: "nama_propinsi", 3: "nama_dati2", 4: "nama",
              7: "status", 10: "jml_kelola_tahun", 18: "lat", 19: "lng", 21: "sistem_operasional"}
    require(all(rows[0][i] == value for i, value in fields.items()), "TPA columns changed")
    technologies = {"Open Dumping": "open_dump", "Control Landfill": "controlled_landfill",
                    "Sanitary Landfill": "sanitary_landfill", None: None}
    coords = Counter(tuple(row[18:20]) for row in rows[1:])
    names = Counter(str(row[4]).strip().casefold() for row in rows[1:])
    seen = set()
    for i, row in enumerate(rows[1:], 2):
        loc = f"Data!{i}"
        require(row[0] == 2024 and row[1] in (1, 2) and row[21] in technologies, loc)
        require(all(isinstance(t, str) and t.strip() for t in row[2:5]), loc)
        labels = tuple(t.strip() for t in row[2:5])
        key = tuple(t.casefold() for t in labels)
        require(key not in seen, f"duplicate TPA reporting key {loc}")
        seen.add(key)
        flags = []
        if not row[21]:
            flags.append("missing_technology")
        if names[key[-1]] > 1:
            flags.append("repeated_name")
        if row[10] is not None and number(row[10]) < 0:
            flags.append("negative_managed_amount")
        lat, lon = row[18:20]
        if lat is None or lon is None:
            lat = lon = None
            flags.append("missing_coordinates")
        else:
            lat, lon = number(lat), number(lon)
            require(-90 <= lat <= 90 and -180 <= lon <= 180, loc)
            if coords[tuple(row[18:20])] > 1:
                flags.append("shared_coordinates")
        for problem in flags:
            issues.append((digest, loc, problem, 2024, "TPA"))
        yield (digest, loc, "IDN", 2024, str(row[1]), *labels, technologies[row[21]],
               lat, lon, row[7], "|".join(flags) or "none")


ADAPTERS = {"thai": ("treatment", thai), "wm": ("treatment_estimate", wm),
            "trade": ("trade", trade), "idn": ("facility_report", idn)}


def checked_path(root, filename, digest):
    path = (root / filename).resolve(strict=True)
    require(path.is_relative_to(root) and path.is_file(), "invalid source path")
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                f"file digest changed: {filename}")
    return path


def build_batch(manifest):
    root = manifest.resolve().parent
    config = json.loads(manifest.read_text(encoding="utf-8"))
    catalog = []
    for name, digest in config["catalogs"].items():
        catalog.extend(prepare("catalog", checked_path(root, name, digest)))
    sizes = {row[0]: int(row[2]) for row in catalog}
    require(len(sizes) == len(catalog), "overlapping catalogs")
    groups, issues = {"catalog": catalog}, []
    require(config["sources"] and set(config["sources"]) <= ADAPTERS.keys(), "unexpected source")
    for kind, source in config["sources"].items():
        digest = source["sha256"]
        path = checked_path(root, source["path"], digest)
        require(sizes.get(digest) == path.stat().st_size, "source absent or wrong size")
        table, adapter = ADAPTERS[kind]
        groups[table] = list(adapter(path, digest, issues))
        require(groups[table], "empty extract")
    return groups, issues


def export(groups, issues, folder):
    folder.mkdir(parents=True, exist_ok=False)
    for name, rows in [*groups.items(), ("issues", issues)]:
        if name == "catalog":
            continue
        fields = (("sha256", "source_record", "reason", "year", "detail") if name == "issues"
                  else TABLES[name][1])
        with (folder / (name + ".csv")).open("x", encoding="utf-8-sig", newline="") as file:
            csv.writer(file).writerows([fields, *rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, help="New private folder for validated CSV files")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--trial", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    groups, issues = build_batch(args.manifest)
    print({kind: len(rows) for kind, rows in groups.items()})
    print(dict(Counter(row[2] for row in issues)))
    if args.out:
        export(groups, issues, args.out)
    if args.trial or args.apply:
        upload_all(groups, args.apply)


if __name__ == "__main__":
    main()
