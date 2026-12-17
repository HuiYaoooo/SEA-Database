"""No research files or database are needed for these checks."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import first_batch as batch


class BatchTest(unittest.TestCase):
    def test_fraction_and_zero(self):
        parts = batch.split_shares([0, 0, 0, 0.4, 0, 0, 99.6])
        self.assertEqual(parts[0], 0)
        self.assertEqual(str(parts[3]), "0.004")

    def test_reject_incomplete_or_rescaled_estimates(self):
        for row in ([100], [None]+[0]*5+[100], [0]*6+[1], [0]*6+[99], [-1]+[0]*5+[101]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                batch.split_shares(row)

    def test_trade_scope_and_missing_weight(self):
        good = dict(partner2Code="0", reporterISO="IDN", partnerISO="USA", netWgt="0")
        def reason(**overrides):
            return batch.trade_reason(dict(good, **overrides), {"IDN", "USA"})
        self.assertIsNone(reason())
        self.assertEqual(reason(partner2Code="36"), "second_partner_detail")
        self.assertEqual(reason(partnerISO="W00"), "world_total")
        self.assertEqual(reason(partnerISO="IDN"), "self_partner")
        self.assertEqual(reason(partnerISO="S19"), "special_partner")
        self.assertEqual(reason(netWgt=""), "missing_net_weight")

    def test_flags(self):
        self.assertTrue(batch.flag("true"))
        self.assertFalse(batch.flag("false"))
        with self.assertRaises(ValueError):
            batch.flag("unknown")

    def test_manifest_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = root / "example.csv"
            data.write_bytes(b"one")
            digest = hashlib.sha256(b"one").hexdigest()
            self.assertEqual(batch.checked_path(root, "example.csv", digest), data)
            data.write_bytes(b"two")
            with self.assertRaises(ValueError):
                batch.checked_path(root, "example.csv", digest)
            child = root / "child"
            child.mkdir()
            with self.assertRaises(ValueError):
                batch.checked_path(child, "../example.csv", hashlib.sha256(b"two").hexdigest())

    def test_repeated_facility_coordinates_do_not_merge(self):
        head = ("tahun periode nama_propinsi nama_dati2 nama x x status x x jml_kelola_tahun "
                "x x x x x x x lat lng x sistem_operasional").split()
        a = [2024, 2, "p", "district a", "place", None, None, "A", None, None, -1]
        a += [None] * 7 + [0, 111, None, None]
        b = a.copy()
        b[3], b[10] = "district b", 100
        issues = []
        with patch.object(batch, "xlsx", return_value=[head, a, b]):
            rows = list(batch.idn(None, "s", issues))
        self.assertEqual(len(rows), 2)
        self.assertIn("shared_coordinates", rows[0][-1])
        self.assertIn("negative_managed_amount", rows[0][-1])
        self.assertIsNone(rows[1][8])

    def test_local_file_status(self):
        from verify_files import check
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data = root / "file"
            digest = hashlib.sha256(b"ok").hexdigest()
            self.assertEqual(check(root, "file", 2, digest), "missing")
            data.write_bytes(b"ok")
            self.assertEqual(check(root, "file", 2, digest), "verified")
            self.assertEqual(check(root, "file", 1, digest), "size_mismatch")
            data.write_bytes(b"no")
            self.assertEqual(check(root, "file", 2, digest), "digest_mismatch")
