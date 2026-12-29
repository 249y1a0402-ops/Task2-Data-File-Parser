import argparse
import sys
import csv
import json
from pathlib import Path
from decimal import Decimal

from .parser import load_growers, parse_file
from .models import REJECT_REASONS


def build_arg_parser():
    p = argparse.ArgumentParser(prog="klparse")
    p.add_argument("exports_dir", type=Path)
    p.add_argument("--growers", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("out"))
    return p


def run(exports_dir, growers_path, out_dir):

    if not exports_dir.is_dir():
        print("Error: exports folder does not exist.")
        return 1

    if not growers_path.is_file():
        print("Error: growers file does not exist.")
        return 1

    growers = load_growers(growers_path)

    files = sorted(exports_dir.glob("*.kl3"))
    records = []
    rejects = []
    ignored = 0
    truncated = []
    mismatch = []

    for file in files:
        result = parse_file(file, growers)

        records.extend(result.records)
        rejects.extend(result.rejects)
        ignored += result.ignored_lines

        if result.truncated:
            truncated.append(file.name)

        if result.count_mismatch:
            mismatch.append(file.name)

    records.sort(key=lambda r: (
        r.centre_id, r.date, 0 if r.shift == "M" else 1, r.token
    ))

    rejects.sort(key=lambda r: (
        r.source_file, r.line_no
    ))

    out_dir.mkdir(parents=True, exist_ok=True)

    with (out_dir / "collections.jsonl").open(
        "w", encoding="utf-8"
    ) as f:
        for r in records:
            f.write(json.dumps(r.to_json_dict()) + "\n")

    with (out_dir / "rejects.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.writer(f)
        writer.writerow([
            "source_file", "line_no", "reason", "raw_line"
        ])
        for r in rejects:
            writer.writerow(r.to_row())

    counts = {reason: 0 for reason in REJECT_REASONS}

    for r in rejects:
        counts[r.reason] += 1

    total = sum((r.kg for r in records), Decimal("0"))

    summary = {
        "files_read": len(files),
        "records_accepted": len(records),
        "kg_accepted": float(round(total, 2)),
        "rejected": counts,
        "ignored_lines": ignored,
        "truncated_files": truncated,
        "count_mismatch_files": mismatch
    }

    with (out_dir / "summary.json").open(
        "w", encoding="utf-8"
    ) as f:
        json.dump(summary, f, indent=2)

    print("Files read:", len(files))
    print("Accepted records:", len(records))
    print("Rejected records:", len(rejects))
    print("Total KG:", summary["kg_accepted"])
    print("Output folder:", out_dir)

    return 0


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    return run(args.exports_dir, args.growers, args.out)


if __name__ == "__main__":
    sys.exit(main())
