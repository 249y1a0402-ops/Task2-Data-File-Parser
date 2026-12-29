from __future__ import annotations

import csv
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from .checksum import kl3_checksum, split_body_and_checksum
from .models import FileResult, Record, Reject


def load_growers(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {
            row["grower_code"].strip(): row["status"].strip()
            for row in csv.DictReader(f)
        }


def parse_date(text):
    for fmt in ("%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError("Invalid date")


def to_decimal(text):
    if not re.fullmatch(r"[0-9]+(?:[.,][0-9]+)?", text):
        raise ValueError("Invalid number")
    return Decimal(text.replace(",", "."))


def parse_file(path, growers):
    path = Path(path)
    result = FileResult(source_file=path.name)
    seen = set()
    accepted = {}
    count = 0
    end_count = None
    has_end = False

    def reject(n, reason, raw):
        result.rejects.append(Reject(path.name, n, reason, raw))

    with path.open(encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            raw = line.strip()
            if not raw:
                continue

            if raw.startswith("#"):
                parts = raw.split()
                if parts[0] == "#CENTRE" and len(parts) >= 2:
                    result.centre_id = parts[1]
                elif parts[0] == "#DATE" and len(parts) >= 2:
                    result.date = parse_date(parts[1])
                elif parts[0] == "#SHIFT" and len(parts) >= 2:
                    result.shift = parts[1]
                elif parts[0] == "#UNIT" and len(parts) >= 2:
                    result.unit = parts[1]
                elif parts[0] == "#END":
                    has_end = True
                    if len(parts) >= 2 and parts[1].isdigit():
                        end_count = int(parts[1])
                continue

            fields = raw.split("|")

            if fields[0] == "X":
                if len(fields) >= 2:
                    token = fields[1]
                    if token in accepted:
                        rec, original = accepted.pop(token)
                        result.records.remove(rec)
                        reject(rec.line_no, "cancelled", original)
                continue

            if fields[0] != "R":
                if "|" in raw:
                    result.ignored_lines += 1
                continue

            count += 1

            if len(fields) != 9:
                reject(n, "malformed", raw)
                continue

            body, checksum = split_body_and_checksum(raw)
            if kl3_checksum(body) != checksum.upper():
                reject(n, "bad_checksum", raw)
                continue

            _, token, grower, time, qty, flc, moisture, leaf, _ = fields
            grower = grower.upper()

            try:
                if not re.fullmatch(r"[0-9]{4}", token):
                    raise ValueError()
                if not re.fullmatch(r"G[0-9]{4}", grower):
                    raise ValueError()
                if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", time):
                    raise ValueError()
                datetime.strptime(time, "%H:%M")
                if leaf not in ("C", "S"):
                    raise ValueError()

                kg = to_decimal(qty)
                fval = to_decimal(flc)
                mval = to_decimal(moisture)
            except ValueError:
                reject(n, "malformed", raw)
                continue

            if token in seen:
                reject(n, "duplicate_token", raw)
                continue
            seen.add(token)

            if grower not in growers:
                reject(n, "unknown_grower", raw)
                continue

            if growers[grower] == "left":
                reject(n, "inactive_grower", raw)
                continue

            if result.unit == "LB":
                kg *= Decimal("0.4536")

            kg = kg.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            if not Decimal("0.50") <= kg <= Decimal("120.00"):
                reject(n, "qty_out_of_range", raw)
                continue

            low, high = (40, 95) if leaf == "C" else (30, 90)
            if not low <= fval <= high:
                reject(n, "flc_out_of_range", raw)
                continue

            if not Decimal("0.5") <= mval <= Decimal("20.0"):
                reject(n, "moisture_out_of_range", raw)
                continue

            rec = Record(
                centre_id=result.centre_id,
                date=result.date,
                shift=result.shift,
                token=token,
                grower_code=grower,
                time=time,
                kg=kg,
                flc=fval,
                moisture=mval,
                leaf="clonal" if leaf == "C" else "seedling",
                source_file=path.name,
                line_no=n
            )
            result.records.append(rec)
            accepted[token] = (rec, raw)

    result.truncated = not has_end
    result.count_mismatch = has_end and end_count != count
    result.rejects.sort(key=lambda r: r.line_no)
    return result
