"""Unit tests for the main module."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import main


class AddTests(unittest.TestCase):
    def test_adds_positive_numbers(self):
        self.assertEqual(main.add(2, 3), 5)

    def test_adds_negative_and_zero(self):
        self.assertEqual(main.add(-4, 4), 0)
        self.assertEqual(main.add(0, 0), 0)

    def test_supports_floats(self):
        self.assertAlmostEqual(main.add(0.1, 0.2), 0.3)

    def test_is_commutative(self):
        self.assertEqual(main.add(7, 12), main.add(12, 7))


class GreetTests(unittest.TestCase):
    def test_default_name(self):
        self.assertEqual(main.greet(), "Hello, World!")

    def test_custom_name(self):
        self.assertEqual(main.greet("Ada"), "Hello, Ada!")

    def test_strips_surrounding_whitespace(self):
        self.assertEqual(main.greet("  Ada  "), "Hello, Ada!")

    def test_blank_name_raises_value_error(self):
        for value in ("", "   ", "\t\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                main.greet(value)


class NormalizeTextTests(unittest.TestCase):
    def test_lowercases_and_collapses_whitespace(self):
        self.assertEqual(main.normalize_text("  Hello   THERE\nworld  "), "hello there world")

    def test_empty_string(self):
        self.assertEqual(main.normalize_text(""), "")

    def test_preserves_single_spaces(self):
        self.assertEqual(main.normalize_text("a b"), "a b")


class MainTests(unittest.TestCase):
    def test_default_argument_prints_default_greeting(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            result = main.main([])
        self.assertEqual(result, 0)
        self.assertEqual(stdout.getvalue().strip(), "Hello, World!")

    def test_uses_first_command_line_argument(self):
        stdout = io.StringIO()
        with redirect_stdout(stdout):
            result = main.main(["Grace"])
        self.assertEqual(result, 0)
        self.assertEqual(stdout.getvalue().strip(), "Hello, Grace!")

    def test_reads_sys_argv_when_no_argument_given(self):
        stdout = io.StringIO()
        with patch.object(main.sys, "argv", ["main.py", "Linus"]), redirect_stdout(stdout):
            result = main.main()
        self.assertEqual(result, 0)
        self.assertEqual(stdout.getvalue().strip(), "Hello, Linus!")

    def test_blank_name_returns_error_code_and_writes_to_stderr(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = main.main(["   "])
        self.assertEqual(result, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("name must not be blank", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
