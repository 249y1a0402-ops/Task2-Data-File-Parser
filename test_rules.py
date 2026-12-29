import tempfile
import unittest
from pathlib import Path

from klparse.parser import parse_file
from klparse.checksum import kl3_checksum


class RuleTests(unittest.TestCase):

    def make_file(self, qty="10.00", grower="G0001",
                  unit="KG", date="14-11-2026",
                  bom=False, cancel=False, duplicate=False,
                  end=True):

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        path = Path(temp.name) / "sample.kl3"

        body = f"R|0001|{grower}|09:30|{qty}|80.0|10.0|C"
        line = body + "|" + kl3_checksum(body)

        lines = [
            "#CENTRE C01",
            f"#DATE {date}",
            "#SHIFT M",
            f"#UNIT {unit}",
            line
        ]

        if duplicate:
            lines.append(line)

        if cancel:
            lines.append("X|0001")

        if end:
            lines.append("#END " + ("2" if duplicate else "1"))

        encoding = "utf-8-sig" if bom else "utf-8"
        path.write_text("\n".join(lines) + "\n", encoding=encoding)

        return parse_file(path, {"G0001": "active"})

    def test_comma_decimal(self):
        r = self.make_file(qty="10,50")
        self.assertEqual(float(r.records[0].kg), 10.50)

    def test_lb_conversion(self):
        r = self.make_file(unit="LB")
        self.assertEqual(float(r.records[0].kg), 4.54)

    def test_bom(self):
        r = self.make_file(bom=True)
        self.assertEqual(len(r.records), 1)

    def test_slash_date(self):
        r = self.make_file(date="2026/11/14")
        self.assertEqual(r.records[0].date, "2026-11-14")

    def test_lowercase_grower(self):
        r = self.make_file(grower="g0001")
        self.assertEqual(r.records[0].grower_code, "G0001")

    def test_cancelled(self):
        r = self.make_file(cancel=True)
        self.assertEqual(len(r.records), 0)
        self.assertEqual(r.rejects[0].reason, "cancelled")

    def test_duplicate(self):
        r = self.make_file(duplicate=True)
        self.assertEqual(r.rejects[0].reason, "duplicate_token")

    def test_missing_end(self):
        r = self.make_file(end=False)
        self.assertTrue(r.truncated)
