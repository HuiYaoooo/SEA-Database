"""Synthetic fixtures only. No account or network needed."""
import csv
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog import HEADER, build, source_urls
from ingest import prepare, TREATMENT


class IngestTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.path = self.root / "trial.csv"
        self.row = dict(zip(TREATMENT, [
            "a" * 64, "table-01-row-3", "VNM", "2020", "msw", "incineration",
            "generated", "500000", "kg/year", "2", "kt/year", "reported", "national", "yes"]))

    def feed(self, *rows):
        with self.path.open("w", newline="", encoding="utf-8-sig") as fp:
            writer = csv.DictWriter(fp, fieldnames=TREATMENT)
            writer.writeheader()
            writer.writerows(rows)
        return prepare("treatment", self.path)

    def test_normalization_and_identical_duplicates(self):
        result = self.feed(self.row, self.row)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][7:9], (500, 2000))

    def test_missing_and_zero_are_distinct(self):
        self.assertEqual(self.feed(dict(self.row, amount="0"))[0][7], 0)
        with self.assertRaises(ValueError):
            self.feed(dict(self.row, amount=""))

    def test_unusable_records(self):
        for k, v in (("scope", "city"), ("total", "0"), ("amount_unit", "t/day"),
                     ("reviewed", "no"), ("basis", "household"), ("amount", "NaN"),
                     ("amount", "3000000"), ("amount", "-4"), ("total", ""),
                     ("year", "unknown"), ("country", "SEA"), ("evidence", "model"),
                     ("sha256", "bad"), ("technology", "unknown")):
            with self.subTest(field=k, value=v), self.assertRaises(ValueError):
                self.feed(dict(self.row, **{k: v}))

    def test_conflicts_and_different_bases(self):
        with self.assertRaises(ValueError):
            self.feed(self.row, dict(self.row, amount="22"))
        self.assertEqual(len(self.feed(self.row, dict(self.row, basis="collected"))), 2)

    def test_catalog_file_verification(self):
        raw = self.root / "paper.txt"
        raw.write_bytes(b"example")
        h = hashlib.sha256(raw.read_bytes()).hexdigest()
        index = self.root / "index.csv"
        with index.open("w", newline="", encoding="utf8") as fp:
            writer = csv.writer(fp)
            writer.writerow("SHA256 新副本相对路径 字节数 一级类别 国家或区域 三级数据或政策类型 识别年份 原文件相对Documents路径 官方标题 来源台账筛选状态".split())
            writer.writerow([h, raw.name, 7, "data", "region", "waste", "2022", "local", "", ""])
        rows = list(build(index, root=self.root))
        with self.path.open("w", newline="", encoding="utf8") as fp:
            writer = csv.writer(fp)
            writer.writerow(HEADER)
            writer.writerows(rows)
        self.assertEqual(prepare("catalog", self.path)[0][-1], f"raw/{h[:2]}/{h}")
        raw.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            list(build(index, root=self.root))

    def test_link_filter(self):
        self.assertEqual(source_urls("https://example.org/a；https://example.org/?token=test"),
                         "https://example.org/a")


if __name__ == "__main__":
    unittest.main()
