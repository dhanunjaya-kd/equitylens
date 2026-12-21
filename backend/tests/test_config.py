"""Regression tests for reading backend .env files."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import config


class DotenvTests(unittest.TestCase):
    def test_first_setting_and_environment_override(self):
        with tempfile.TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            for encoding in ("utf-8", "utf-8-sig"):
                with self.subTest(encoding=encoding):
                    dotenv.write_text("EQL_PORT=8912\nEQL_HOST=localhost\n", encoding=encoding)
                    with patch.dict(os.environ, {"EQL_HOST": "127.0.0.1"}, clear=True):
                        config._load_dotenv(dotenv)
                        self.assertEqual(os.environ.get("EQL_PORT"), "8912")
                        self.assertEqual(os.environ["EQL_HOST"], "127.0.0.1")

    def test_missing_key_does_not_hide_later_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            dotenv = Path(directory) / ".env"
            dotenv.write_text(" =orphan\nEQL_PORT=8912\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                config._load_dotenv(dotenv)
                self.assertEqual(os.environ.get("EQL_PORT"), "8912")
