# CSV Data Cleaner

Cleans messy customer spreadsheets: duplicate rows, empty rows, inconsistent
phone/email formats and extra spaces — with a before/after report.

## What it fixes
- Exact duplicate rows removed
- Empty rows dropped
- Phone numbers standardized (removes +91 / 0 prefix, spaces, dashes)
- Emails lowercased, names title-cased
- Extra whitespace trimmed everywhere

## Run it
```bash
python3 clean_data.py sample-messy.csv sample-clean.csv
```

Output:
```
Rows before: 5
Rows after:  3
Empty dropped: 1, duplicates dropped: 1
```

Pure Python standard library, no dependencies.
