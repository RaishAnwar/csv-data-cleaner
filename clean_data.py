#!/usr/bin/env python3
"""Clean a messy customer CSV: trim spaces, fix phone/email case,
drop exact duplicates and empty rows, write a before/after report.

Usage: python3 clean_data.py messy.csv clean.csv
No third-party packages needed.
"""
import csv
import re
import sys
from pathlib import Path


def clean_phone(value):
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python3 clean_data.py input.csv output.csv")
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    rows = list(csv.DictReader(src.open(newline="", encoding="utf-8-sig")))
    before = len(rows)

    seen = set()
    cleaned = []
    dropped_empty = dropped_dup = 0
    for row in rows:
        out = {}
        for key, value in row.items():
            key = (key or "").strip().lower()
            value = re.sub(r"\s+", " ", (value or "")).strip()
            if key in ("phone", "mobile", "contact"):
                value = clean_phone(value)
            elif key == "email":
                value = value.lower()
            elif key == "name":
                value = value.title()
            out[key] = value
        if not any(out.values()):
            dropped_empty += 1
            continue
        marker = tuple(out.values())
        if marker in seen:
            dropped_dup += 1
            continue
        seen.add(marker)
        cleaned.append(out)

    fields = list(cleaned[0].keys()) if cleaned else []
    with dst.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(cleaned)

    print(f"Rows before: {before}")
    print(f"Rows after:  {len(cleaned)}")
    print(f"Empty dropped: {dropped_empty}, duplicates dropped: {dropped_dup}")
    print(f"Written: {dst}")


if __name__ == "__main__":
    main()
