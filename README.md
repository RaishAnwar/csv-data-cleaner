# CSV Data Cleaner

A small command-line tool that cleans a messy customer CSV — stray
spaces, inconsistent name/city casing, mixed phone formats, duplicate
and empty rows — and prints a report of exactly what it changed.

> **Concept / demo project.** This is a portfolio demonstration built
> with sample data. It shows the cleaning rules, edge-case handling and
> reporting approach I would apply to a real client file; it is not a
> hosted product and no real customer data is included.

## Install

Nothing to install. It uses only the Python standard library.

- Python 3.8 or newer
- Check with `python3 --version`

## Run

```bash
python3 clean_data.py sample-messy.csv sample-clean.csv
```

Optional: if the file's phone numbers are in one country's national
format, pass that country code so they are converted to international
form and duplicates across formats are detected:

```bash
python3 clean_data.py customers.csv customers-clean.csv --country-code 44
```

The output path must be different from the input path — the tool
refuses to overwrite your original data.

### Example report

Running it on the included sample prints:

```text
Rows before: 10
Rows after:  8
Empty rows dropped: 1
Duplicate rows dropped: 1
Blank lines skipped: 0
Values trimmed / whitespace collapsed: 3
Names re-cased: 2
Cities re-cased: 6
Emails fixed (case/spaces): 3
Phones normalised: 9
Ragged rows padded: 0
Rows with extra values kept in extra_N columns: 0
Duplicate headers renamed: 0
Blank headers renamed: 0
Emails flagged for review: 0
Phones flagged for review: 0
Written: sample-clean.csv
```

## What it fixes

| Problem in the file | What the tool does |
|---|---|
| Leading/trailing spaces, double spaces, tabs | Trims and collapses whitespace in every field |
| `+1 (415) 555-0132`, `+44 20 7946 0958`, `0031 6 1234 5678` | Normalises to `+14155550132`, `+442079460958`, `+31612345678` — country code kept, `00` becomes `+` |
| National numbers like `020 7946 0018` | Left as digits (`02079460018`); no country is guessed. With `--country-code 44` they become `+442079460018` |
| Phone extension `... x89` | Kept as ` x89`, not merged into the number |
| `JAMES@Example.COM`, `sofia @ example.it` | Lower-cased, stray spaces removed |
| `JAMES MCDONALD`, `PIETER VAN DER BERG`, `SAOIRSE O'BRIEN` | Re-cased to `James McDonald`, `Pieter van der Berg`, `Saoirse O'Brien` |
| Names typed in mixed case (`DeAndre`) | Trusted and left exactly as typed |
| `san francisco`, `LONDON` in the city column | Re-cased to `San Francisco`, `London` |
| Empty rows, blank lines | Dropped / skipped and counted |
| Same customer twice in different formats | Detected after cleaning and dropped as a duplicate |
| Rows with too few / too many values | Padded, or extra values kept in `extra_1`, `extra_2`, ... columns — nothing is silently thrown away |
| Duplicate or blank column headers | Renamed (`name`, `name_2`, `column_3`) so no column overwrites another |
| Header-only file, or every row empty | Output still contains the header row |
| Invalid email / phone (`not-an-email`, `123`) | Kept in the output and flagged in the report with its row number for human review — never dropped or guessed |

Column types are recognised from the header name: `phone`, `mobile`,
`telephone`, `contact` (and variants like `phone_number`) are treated
as phones; `email` / `email_address` as emails; `name`, `full_name`,
`first_name`, `last_name` as names; `city`, `town` as cities. All other
columns get whitespace trimming only. Headers are normalised to
lower-case with underscores (`First Name` → `first_name`).

## Sample data

`sample-messy.csv` is an international sample (US, UK, Dutch, German,
French, Italian and Irish customers) containing mixed-case names,
`+1`/`+44`/`0031` phone formats, one national-format number, an email
with stray spaces, a duplicate customer written two ways, and an empty
row. `sample-clean.csv` is the exact expected output, and a test
verifies the tool reproduces it.

## Architecture

One file, standard library only (`csv`, `re`, `argparse`, `pathlib`):

- `clean_phone()` / `clean_email()` / `smart_case()` — field-level
  cleaners. Phone and email also return a "flagged" marker instead of
  failing, so bad values are reported, not hidden.
- `normalise_headers()` — makes headers unique and machine-friendly
  without losing a column.
- `clean_rows()` — pads/extends ragged rows, applies the right cleaner
  per column, drops empty and duplicate rows, and counts every kind of
  fix for the report.
- `main()` — CLI: refuses same input/output file (including via
  symlink), reads UTF-8 (BOM tolerated), and turns missing-file,
  empty-file and non-UTF-8 problems into plain error messages with
  exit code 2 instead of tracebacks.

The whole file is read into memory before writing, which keeps the
logic simple and makes duplicate detection exact.

## Tests

40 standard-library `unittest` tests cover phone formats (US/UK/EU,
`00` prefix, extensions, country-code conversion), name casing
(McDonald, O'Brien, particles, hyphenated names, mixed case), email
fixing/flagging, ragged rows, duplicate/blank headers, empty and
header-only files, same-path refusal, BOM and non-UTF-8 input, and the
sample files end to end.

```bash
python3 -m unittest discover -s tests -v
```

Latest run: **40 tests, all passing** (see `tests/test-output.txt`).

## Limitations

- **National phone numbers need `--country-code`.** Without it,
  `+91 98765 43210` and `9876543210` are treated as different numbers,
  so that duplicate will not be detected. The tool will not guess a
  country, because guessing corrupts data.
- **Phone/email checks are shape checks, not verification.** A number
  can be well-formed but disconnected; an email can be well-formed but
  undeliverable. Flagged values need a human decision.
- **Name casing is heuristic.** `MACARTHUR` becomes `Macarthur`
  (only the `Mc` prefix is special-cased), and acronyms typed in
  capitals are re-cased (`NYC` → `Nyc`). Names already typed in
  plausible mixed case are never touched.
- **Duplicates are exact matches after cleaning.** Near-duplicates
  (typos, `Bob` vs `Robert`, same person with a different email) are
  not merged — that needs fuzzy matching and a review step.
- **UTF-8 input only.** Files saved in legacy encodings (e.g.
  Windows-1252 from older Excel) are rejected with instructions to
  re-save as CSV UTF-8, rather than being decoded incorrectly.
- **In-memory processing.** Fine for typical customer lists (tens of
  thousands of rows); not designed for multi-gigabyte files.
- Embedded line breaks inside a quoted field are collapsed to a single
  space, as part of whitespace normalisation.
