#!/usr/bin/env python3
"""Tests for clean_data.py (standard-library unittest only).

Run from the project folder:
    python3 -m unittest discover -s tests -v
"""

import csv
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clean_data
from clean_data import clean_email, clean_phone, clean_rows, main, smart_case

PROJECT = Path(__file__).resolve().parent.parent


class PhoneTests(unittest.TestCase):
    def test_us_number_keeps_country_code(self):
        self.assertEqual(clean_phone("+1 (415) 555-0132"),
                         ("+14155550132", False))

    def test_uk_number_keeps_country_code(self):
        self.assertEqual(clean_phone("+44 20 7946 0958"),
                         ("+442079460958", False))

    def test_double_zero_prefix_becomes_plus(self):
        self.assertEqual(clean_phone("0031 6 1234 5678"),
                         ("+31612345678", False))

    def test_national_number_keeps_trunk_zero(self):
        # No country is guessed: a UK national number stays national.
        self.assertEqual(clean_phone("020 7946 0018"),
                         ("02079460018", False))

    def test_india_international_not_stripped(self):
        self.assertEqual(clean_phone("+91 98765 43210"),
                         ("+919876543210", False))

    def test_extension_preserved_not_merged(self):
        self.assertEqual(clean_phone("+1 415 555 0132 x89"),
                         ("+14155550132 x89", False))

    def test_too_short_flagged_and_kept(self):
        self.assertEqual(clean_phone("123"), ("123", True))

    def test_letters_flagged_and_kept(self):
        self.assertEqual(clean_phone("call me"), ("call me", True))

    def test_country_code_converts_national_formats(self):
        # With the file's country known, all three spellings agree.
        for raw in ("+91 98765 43210", "098765 43210", "9876543210",
                    "919876543210"):
            self.assertEqual(clean_phone(raw, "91"),
                             ("+919876543210", False), raw)

    def test_country_code_uk_trunk(self):
        self.assertEqual(clean_phone("020 7946 0018", "44"),
                         ("+442079460018", False))

    def test_empty_phone(self):
        self.assertEqual(clean_phone(""), ("", False))


class NameTests(unittest.TestCase):
    def test_mcdonald_from_shouting(self):
        self.assertEqual(smart_case("JAMES MCDONALD"), "James McDonald")

    def test_mcdonald_from_mixed_shouting(self):
        self.assertEqual(smart_case("james McDONALD"), "James McDonald")

    def test_mixed_case_trusted(self):
        self.assertEqual(smart_case("DeAndre McDonald"), "DeAndre McDonald")

    def test_obrien(self):
        self.assertEqual(smart_case("SAOIRSE O'BRIEN"), "Saoirse O'Brien")

    def test_particles_stay_lowercase(self):
        self.assertEqual(smart_case("PIETER VAN DER BERG"),
                         "Pieter van der Berg")
        self.assertEqual(smart_case("Pieter van der Berg"),
                         "Pieter van der Berg")

    def test_hyphenated(self):
        self.assertEqual(smart_case("ANNA-MARIA MÜLLER"), "Anna-Maria Müller")
        self.assertEqual(smart_case("jean-luc picard"), "Jean-Luc Picard")

    def test_city_casing(self):
        self.assertEqual(smart_case("san francisco"), "San Francisco")
        self.assertEqual(smart_case("LONDON"), "London")


class EmailTests(unittest.TestCase):
    def test_lowercased(self):
        self.assertEqual(clean_email("JAMES@Example.COM"),
                         ("james@example.com", False))

    def test_stray_spaces_removed(self):
        self.assertEqual(clean_email(" sofia.rossi @ example.it "),
                         ("sofia.rossi@example.it", False))

    def test_invalid_flagged_and_kept(self):
        self.assertEqual(clean_email("not-an-email"), ("not-an-email", True))
        self.assertEqual(clean_email("foo@@bar..com"), ("foo@@bar..com", True))

    def test_empty_email(self):
        self.assertEqual(clean_email(""), ("", False))


class RowTests(unittest.TestCase):
    def test_duplicate_after_cleaning_dropped(self):
        headers, rows, stats = clean_rows(
            ["Name", "Phone", "Email", "City"],
            [["james McDONALD", "+1 (415) 555-0132", "JAMES@EXAMPLE.COM",
              "san francisco"],
             ["James McDonald", "+1 415.555.0132", "james@example.com",
              "San Francisco"]])
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["duplicates_dropped"], 1)

    def test_empty_row_dropped(self):
        _, rows, stats = clean_rows(["Name", "Phone"],
                                    [["", ""], ["Alice", "4155550132"]])
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats["empty_dropped"], 1)

    def test_ragged_extra_values_kept(self):
        headers, rows, stats = clean_rows(
            ["Name", "Phone"],
            [["Alice", "+1 415 555 0132", "EXTRA1", "EXTRA2"]])
        self.assertEqual(headers, ["name", "phone", "extra_1", "extra_2"])
        self.assertEqual(rows[0][2:], ["EXTRA1", "EXTRA2"])
        self.assertEqual(stats["rows_with_extra_values"], 1)

    def test_ragged_short_row_padded(self):
        headers, rows, stats = clean_rows(
            ["Name", "Phone", "Email", "City"], [["Alice", "4155550132"]])
        self.assertEqual(rows, [["Alice", "4155550132", "", ""]])
        self.assertEqual(stats["ragged_rows_padded"], 1)

    def test_duplicate_headers_renamed_not_overwritten(self):
        headers, rows, stats = clean_rows(
            ["Name", "Name", "Phone", "Phone"],
            [["Alice Smith", "Alice S.", "+1 415 555 0132", "4155550132"]])
        self.assertEqual(headers, ["name", "name_2", "phone", "phone_2"])
        self.assertEqual(rows[0][0], "Alice Smith")   # first column kept
        self.assertEqual(rows[0][2], "+14155550132")
        self.assertEqual(stats["duplicate_headers_renamed"], 2)

    def test_blank_header_renamed(self):
        headers, _, stats = clean_rows(["Name", ""], [["Alice", "x"]])
        self.assertEqual(headers, ["name", "column_2"])
        self.assertEqual(stats["blank_headers_renamed"], 1)

    def test_header_only_keeps_header(self):
        headers, rows, stats = clean_rows(["Name", "Phone"], [])
        self.assertEqual(headers, ["name", "phone"])
        self.assertEqual(rows, [])
        self.assertEqual(stats["rows_after"], 0)

    def test_all_rows_dropped_keeps_header(self):
        headers, rows, _ = clean_rows(["Name", "Phone"], [["", ""], [" ", " "]])
        self.assertEqual(headers, ["name", "phone"])
        self.assertEqual(rows, [])

    def test_flagged_values_counted_with_row_numbers(self):
        _, rows, stats = clean_rows(
            ["Name", "Phone", "Email"],
            [["Bad", "123", "not-an-email"]])
        self.assertEqual(len(rows), 1)                # kept, not dropped
        self.assertEqual(stats["phones_flagged"], 1)
        self.assertEqual(stats["emails_flagged"], 1)
        self.assertEqual([r[0] for r in stats["flagged_rows"]], [2, 2])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in args])
        return code, out.getvalue(), err.getvalue()

    def write(self, name, content, encoding="utf-8"):
        path = self.dir / name
        path.write_text(content, encoding=encoding)
        return path

    def test_sample_files_match(self):
        dst = self.dir / "out.csv"
        code, report, _ = self.run_cli(PROJECT / "sample-messy.csv", dst)
        self.assertEqual(code, 0)
        self.assertEqual(dst.read_text(encoding="utf-8"),
                         (PROJECT / "sample-clean.csv").read_text(
                             encoding="utf-8"))
        self.assertIn("Duplicate rows dropped: 1", report)
        self.assertIn("Empty rows dropped: 1", report)

    def test_empty_file_is_clean_error_no_output(self):
        src = self.write("empty.csv", "")
        dst = self.dir / "out.csv"
        code, _, err = self.run_cli(src, dst)
        self.assertEqual(code, 2)
        self.assertIn("empty", err)
        self.assertFalse(dst.exists())

    def test_header_only_writes_header(self):
        src = self.write("h.csv", "Name,Phone,Email,City\n")
        dst = self.dir / "out.csv"
        code, _, _ = self.run_cli(src, dst)
        self.assertEqual(code, 0)
        self.assertEqual(dst.read_text(encoding="utf-8"),
                         "name,phone,email,city\n")

    def test_same_input_output_refused_and_input_untouched(self):
        src = self.write("same.csv", "Name,Phone\nAlice,4155550132\n")
        before = src.read_text(encoding="utf-8")
        code, _, err = self.run_cli(src, src)
        self.assertEqual(code, 2)
        self.assertIn("refusing to overwrite", err)
        self.assertEqual(src.read_text(encoding="utf-8"), before)

    def test_missing_input_is_clean_error(self):
        code, _, err = self.run_cli(self.dir / "nope.csv",
                                    self.dir / "out.csv")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_bom_tolerated(self):
        src = self.dir / "bom.csv"
        src.write_bytes(b"\xef\xbb\xbfName,Phone\nBom User,4155550132\n")
        dst = self.dir / "out.csv"
        code, _, _ = self.run_cli(src, dst)
        self.assertEqual(code, 0)
        with dst.open(newline="", encoding="utf-8") as fh:
            self.assertEqual(list(csv.reader(fh))[0], ["name", "phone"])

    def test_non_utf8_is_clean_error(self):
        src = self.dir / "latin1.csv"
        src.write_bytes(b"Name,Phone\nRen\xe9e,4155550132\n")
        code, _, err = self.run_cli(src, self.dir / "out.csv")
        self.assertEqual(code, 2)
        self.assertIn("UTF-8", err)

    def test_invalid_country_code_is_clean_error(self):
        src = self.write("a.csv", "Name,Phone\nAlice,4155550132\n")
        code, _, err = self.run_cli(src, self.dir / "out.csv",
                                    "--country-code", "abc")
        self.assertEqual(code, 2)
        self.assertIn("country-code", err)

    def test_quoted_commas_survive(self):
        src = self.write("q.csv",
                         'Name,Phone,City\n"Smith, John",4155550132,'
                         '"New York"\n')
        dst = self.dir / "out.csv"
        code, _, _ = self.run_cli(src, dst)
        self.assertEqual(code, 0)
        with dst.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[1][0], "Smith, John")


if __name__ == "__main__":
    unittest.main()
