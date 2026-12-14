#!/usr/bin/env python3
"""Clean a messy customer CSV and print a before/after report.

What it fixes:
  * trims and collapses whitespace in every field
  * normalises phone numbers, keeping the international "+" country code
    (e.g. "+1 (415) 555-0132" -> "+14155550132", "0044 ..." -> "+44...")
  * lower-cases email addresses and removes stray spaces in them
  * re-cases names and cities carefully (McDonald, O'Brien, van der Berg,
    Anna-Maria) without flattening names that were typed in mixed case
  * drops empty rows and exact duplicates (compared after cleaning)
  * survives ragged rows, duplicate/blank headers, and header-only files
    instead of crashing or silently losing data

Invalid emails/phones are never dropped or guessed at: the value is kept
and flagged in the report so a human can review it.

Usage:
    python3 clean_data.py messy.csv clean.csv

Standard library only. Input is read as UTF-8 (a BOM is tolerated);
output is UTF-8 with "\\n" line endings.
"""

import argparse
import csv
import re
import sys
from pathlib import Path

# Header names (after normalisation) that get type-specific cleaning.
PHONE_HEADERS = {"phone", "phone_number", "mobile", "mobile_number",
                 "telephone", "cell", "contact"}
EMAIL_HEADERS = {"email", "e_mail", "email_address"}
NAME_HEADERS = {"name", "full_name", "first_name", "last_name",
                "customer_name", "contact_name"}
CITY_HEADERS = {"city", "town"}

# Name particles that stay lower-case when they are not the first word,
# e.g. "Pieter van der Berg", "Rio de Janeiro".
PARTICLES = {"van", "von", "der", "den", "de", "del", "della", "di",
             "da", "das", "dos", "le", "la", "bin", "ibn", "al", "ter", "ten"}

_EXTENSION_RE = re.compile(r"(?i)(?:ext\.?|extension|x|#)\s*(\d{1,6})\s*$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# --------------------------------------------------------------------------
# Field-level cleaners. Each returns the cleaned string; phone/email also
# return a flag so the report can count values that need human review.
# --------------------------------------------------------------------------

def collapse_whitespace(value):
    """Trim ends and collapse internal whitespace runs to one space."""
    return re.sub(r"\s+", " ", value or "").strip()


def _smart_title_part(part):
    """Title-case one hyphen-free name part, e.g. "o'brien" -> "O'Brien"."""
    if not part:
        return part
    lower = part.lower()
    if lower.startswith("mc") and len(part) > 2:
        return "Mc" + lower[2:].capitalize()
    if "'" in part:
        head, _, tail = part.partition("'")
        if len(head) == 1:            # O'Brien, D'Artagnan
            return head.upper() + "'" + tail.lower().capitalize()
        return head.lower().capitalize() + "'" + tail.lower()  # Don't
    return lower.capitalize()


def smart_case(value):
    """Re-case a name/city without mangling it.

    A word typed in plausible mixed case (McDonald, DeAndre) is trusted
    and left alone. Words typed ALL-UPPER, all-lower, or with shouting
    capitals inside (McDONALD) are re-cased, with particles (van, der,
    de, ...) kept lower-case mid-name.
    """
    words = value.split(" ")
    out = []
    for index, word in enumerate(words):
        if not word:
            continue
        if index > 0 and word.lower() in PARTICLES:
            out.append(word.lower())
        elif _looks_intentional(word):
            out.append(word)          # mixed case: author knew best
        else:
            out.append("-".join(_smart_title_part(p) for p in word.split("-")))
    return " ".join(out)


def _looks_intentional(word):
    """True for McDonald/DeAndre-style casing, False for McDONALD/JAMES."""
    return bool(re.search(r"[a-z][A-Z][a-z]", word)) and \
        not re.search(r"[A-Z]{2,}", word)


def clean_phone(value, country_code=""):
    """Normalise a phone number. Returns (cleaned, flagged).

    International numbers keep their country code: a leading "+" is
    preserved and a leading "00" becomes "+". National-format numbers
    are reduced to digits only, trunk "0" included, because guessing a
    country would corrupt them -- unless the caller passes the file's
    country_code (e.g. "91"), in which case national numbers are
    converted to international form so "+91 98765 43210", "098765 43210"
    and "9876543210" all become the same number. An extension is kept
    as " x89". Anything that does not look like a plausible number
    (letters, too few/many digits) is kept as typed and flagged.
    """
    text = collapse_whitespace(value)
    if not text:
        return "", False

    extension = ""
    match = _EXTENSION_RE.search(text)
    # Only treat a trailing x/ext as an extension if digits precede it.
    if match and re.search(r"\d", text[:match.start()]):
        extension = " x" + match.group(1)
        text = text[:match.start()].strip()

    if re.search(r"[A-Za-z]", text):
        return collapse_whitespace(value), True     # e.g. "call me"
    digits = re.sub(r"\D", "", text)

    if text.startswith("+"):
        cleaned, plausible = "+" + digits, 7 <= len(digits) <= 15
    elif digits.startswith("00") and len(digits) >= 9:
        cleaned, plausible = "+" + digits[2:], 7 <= len(digits) - 2 <= 15
    elif "+" in text:
        return collapse_whitespace(value), True     # "+" not at the front
    elif country_code:
        national = digits[1:] if digits.startswith("0") else digits
        if digits.startswith(country_code) and \
                len(digits) >= len(country_code) + 9:
            cleaned = "+" + digits          # country code already there
        else:
            cleaned = "+" + country_code + national
        plausible = 7 <= len(cleaned) - 1 <= 15
    else:
        cleaned, plausible = digits, 7 <= len(digits) <= 15

    if not plausible:
        return collapse_whitespace(value), True
    return cleaned + extension, False


def clean_email(value):
    """Lower-case an email and remove stray spaces. Returns (cleaned, flagged).

    Validation is deliberately a basic shape check, not full RFC 5322;
    flagged addresses are kept in the output for human review.
    """
    text = re.sub(r"\s+", "", value or "").lower()
    if not text:
        return "", False
    flagged = not _EMAIL_RE.match(text) or ".." in text
    return text, flagged


# --------------------------------------------------------------------------
# Header handling
# --------------------------------------------------------------------------

def normalise_headers(raw_headers):
    """Normalise header names and make them unique.

    " First Name " -> "first_name". Blank headers become "column_N" and
    duplicates get a numeric suffix ("name", "name_2") so no column of
    data is silently overwritten. Returns (headers, stats).
    """
    headers, seen = [], set()
    stats = {"blank_headers_renamed": 0, "duplicate_headers_renamed": 0}
    for position, raw in enumerate(raw_headers, start=1):
        name = re.sub(r"[^a-z0-9]+", "_", (raw or "").strip().lower()).strip("_")
        if not name:
            name = f"column_{position}"
            stats["blank_headers_renamed"] += 1
        if name in seen:
            stats["duplicate_headers_renamed"] += 1
            suffix = 2
            while f"{name}_{suffix}" in seen:
                suffix += 1
            name = f"{name}_{suffix}"
        seen.add(name)
        headers.append(name)
    return headers, stats


def _field_type(header):
    """Cleaning type for a header; "phone_2" still counts as a phone."""
    base = re.sub(r"_\d+$", "", header)
    if base in PHONE_HEADERS:
        return "phone"
    if base in EMAIL_HEADERS:
        return "email"
    if base in NAME_HEADERS:
        return "name"
    if base in CITY_HEADERS:
        return "city"
    return "text"


# --------------------------------------------------------------------------
# Row cleaning
# --------------------------------------------------------------------------

def clean_rows(raw_headers, raw_rows, country_code=""):
    """Clean data rows. Returns (headers, cleaned_rows, stats).

    Rows shorter than the header are padded with empty fields; rows with
    extra values gain "extra_N" columns so nothing is thrown away.
    """
    headers, stats = normalise_headers(raw_headers)
    stats.update({
        "rows_before": 0, "blank_lines_skipped": 0,
        "empty_dropped": 0, "duplicates_dropped": 0,
        "ragged_rows_padded": 0, "rows_with_extra_values": 0,
        "values_trimmed": 0, "names_recased": 0, "cities_recased": 0,
        "emails_fixed": 0, "emails_flagged": 0,
        "phones_normalised": 0, "phones_flagged": 0,
        "flagged_rows": [],
    })

    data_rows = []
    for row in raw_rows:
        if not row:                       # truly blank line in the file
            stats["blank_lines_skipped"] += 1
            continue
        data_rows.append(row)
    stats["rows_before"] = len(data_rows)

    width = max([len(headers)] + [len(r) for r in data_rows])
    while len(headers) < width:
        headers.append(f"extra_{len(headers) - len(raw_headers) + 1}")
    types = [_field_type(h) for h in headers]

    cleaned, seen = [], set()
    for row_number, row in enumerate(data_rows, start=2):  # +1 for header
        if len(row) < len(raw_headers):
            stats["ragged_rows_padded"] += 1
        elif len(row) > len(raw_headers):
            stats["rows_with_extra_values"] += 1
        row = list(row) + [""] * (width - len(row))

        out = []
        for raw_value, field_type in zip(row, types):
            value = collapse_whitespace(raw_value)
            if value != (raw_value or ""):
                stats["values_trimmed"] += 1
            if field_type == "phone" and value:
                value, flagged = clean_phone(value, country_code)
                if flagged:
                    stats["phones_flagged"] += 1
                    stats["flagged_rows"].append(
                        (row_number, "phone", value))
                elif value != collapse_whitespace(raw_value):
                    stats["phones_normalised"] += 1
            elif field_type == "email" and value:
                value, flagged = clean_email(value)
                if flagged:
                    stats["emails_flagged"] += 1
                    stats["flagged_rows"].append(
                        (row_number, "email", value))
                elif value != collapse_whitespace(raw_value):
                    stats["emails_fixed"] += 1
            elif field_type in ("name", "city") and value:
                recased = smart_case(value)
                if recased != value:
                    key = "names_recased" if field_type == "name" \
                        else "cities_recased"
                    stats[key] += 1
                value = recased
            out.append(value)

        if not any(out):
            stats["empty_dropped"] += 1
            continue
        marker = tuple(out)
        if marker in seen:
            stats["duplicates_dropped"] += 1
            continue
        seen.add(marker)
        cleaned.append(out)

    stats["rows_after"] = len(cleaned)
    return headers, cleaned, stats


def format_report(stats, dst):
    lines = [
        f"Rows before: {stats['rows_before']}",
        f"Rows after:  {stats['rows_after']}",
        f"Empty rows dropped: {stats['empty_dropped']}",
        f"Duplicate rows dropped: {stats['duplicates_dropped']}",
        f"Blank lines skipped: {stats['blank_lines_skipped']}",
        f"Values trimmed / whitespace collapsed: {stats['values_trimmed']}",
        f"Names re-cased: {stats['names_recased']}",
        f"Cities re-cased: {stats['cities_recased']}",
        f"Emails fixed (case/spaces): {stats['emails_fixed']}",
        f"Phones normalised: {stats['phones_normalised']}",
        f"Ragged rows padded: {stats['ragged_rows_padded']}",
        f"Rows with extra values kept in extra_N columns: "
        f"{stats['rows_with_extra_values']}",
        f"Duplicate headers renamed: {stats['duplicate_headers_renamed']}",
        f"Blank headers renamed: {stats['blank_headers_renamed']}",
        f"Emails flagged for review: {stats['emails_flagged']}",
        f"Phones flagged for review: {stats['phones_flagged']}",
    ]
    for row_number, kind, value in stats["flagged_rows"]:
        lines.append(f"  ! row {row_number}: {kind} {value!r} kept as-is")
    lines.append(f"Written: {dst}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Clean a messy customer CSV and print a report.")
    parser.add_argument("input", help="input CSV file")
    parser.add_argument("output", help="output CSV file (must differ "
                                       "from the input)")
    parser.add_argument("--country-code", default="", metavar="CC",
                        help="country code of national-format numbers in "
                             "this file, e.g. 91 or 44; converts them to "
                             "international form. Omit to leave national "
                             "numbers untouched.")
    args = parser.parse_args(argv)
    src, dst = Path(args.input), Path(args.output)
    country_code = args.country_code.lstrip("+")
    if country_code and not (country_code.isdigit()
                             and 1 <= len(country_code) <= 4):
        print(f"Error: --country-code must be 1-4 digits, "
              f"got {args.country_code!r}.", file=sys.stderr)
        return 2

    if not src.is_file():
        print(f"Error: input file not found: {src}", file=sys.stderr)
        return 2
    same = src.resolve() == dst.resolve()
    if not same and dst.exists():
        try:
            same = src.samefile(dst)      # catches symlinks/hard links
        except OSError:
            same = False
    if same:
        print("Error: output path is the same file as the input; "
              "refusing to overwrite the original data.", file=sys.stderr)
        return 2

    try:
        with src.open(newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.reader(fh))
    except UnicodeDecodeError:
        print(f"Error: {src} is not valid UTF-8. Re-save it as UTF-8 "
              "(in Excel: Save As -> CSV UTF-8) and try again.",
              file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Error: could not read {src}: {exc.strerror}",
              file=sys.stderr)
        return 2

    # Skip leading blank lines; the first non-blank row is the header.
    while rows and not rows[0]:
        rows.pop(0)
    if not rows:
        print(f"Error: {src} is empty; there is no header row to clean.",
              file=sys.stderr)
        return 2

    headers, cleaned, stats = clean_rows(rows[0], rows[1:],
                                         country_code)

    try:
        with dst.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(cleaned)
    except OSError as exc:
        print(f"Error: could not write {dst}: {exc.strerror}",
              file=sys.stderr)
        return 2

    print(format_report(stats, dst))
    return 0


if __name__ == "__main__":
    sys.exit(main())
