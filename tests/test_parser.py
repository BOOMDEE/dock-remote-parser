from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fitz

from dock_remote_parser.cli import (
    HARD_MAX_TEXT_BYTES,
    ParseError,
    ParserLimits,
    limits_from_environment,
    parse_pdf,
)


class ParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="dock-parser-tests-")
        self.root = Path(self.temporary.name)
        self.inbox = self.root / "inbox"
        self.outbox = self.root / "outbox"
        self.inbox.mkdir()
        self.outbox.mkdir()
        self.pdf = self.inbox / "sample.pdf"
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "bounded local parser test")
        document.save(self.pdf)
        document.close()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_parse_writes_bounded_result_and_digest(self) -> None:
        limits = ParserLimits(max_input_bytes=1024 * 1024, max_pages=10, max_text_bytes=4096, max_seconds=15)
        summary = parse_pdf(self.pdf, self.root, limits)
        result_path = self.outbox / f"{summary['job_id']}.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        self.assertEqual(result["sha256"], summary["sha256"])
        self.assertEqual(result["page_count"], 1)
        self.assertIn("bounded local parser test", result["text"])
        self.assertFalse(result["truncated"])
        self.assertEqual(result_path.stat().st_mode & 0o777, 0o600)

    def test_rejects_input_outside_inbox(self) -> None:
        outside = self.root / "outside.pdf"
        outside.write_bytes(self.pdf.read_bytes())
        with self.assertRaisesRegex(ParseError, "input_outside_inbox"):
            parse_pdf(outside, self.root)

    def test_rejects_symlink(self) -> None:
        link = self.inbox / "link.pdf"
        link.symlink_to(self.pdf)
        with self.assertRaisesRegex(ParseError, "input_unavailable_or_symlink"):
            parse_pdf(link, self.root)

    def test_rejects_oversized_input(self) -> None:
        limits = ParserLimits(max_input_bytes=1, max_pages=10, max_text_bytes=4096, max_seconds=15)
        with self.assertRaisesRegex(ParseError, "input_size_limit_exceeded"):
            parse_pdf(self.pdf, self.root, limits)

    def test_truncates_text_at_configured_byte_limit(self) -> None:
        limits = ParserLimits(max_input_bytes=1024 * 1024, max_pages=10, max_text_bytes=8, max_seconds=15)
        summary = parse_pdf(self.pdf, self.root, limits)
        result = json.loads((self.outbox / f"{summary['job_id']}.json").read_text(encoding="utf-8"))
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(result["text"].encode("utf-8")), 8)

    def test_rejects_environment_override_above_hard_cap(self) -> None:
        with patch.dict(os.environ, {"DOCK_PARSER_MAX_TEXT_BYTES": str(HARD_MAX_TEXT_BYTES + 1)}):
            with self.assertRaisesRegex(ParseError, "configuration_exceeds_hard_limit"):
                limits_from_environment()

    def test_rejects_symlinked_output_directory(self) -> None:
        external = self.root / "external"
        external.mkdir()
        self.outbox.rmdir()
        self.outbox.symlink_to(external, target_is_directory=True)
        limits = ParserLimits(max_input_bytes=1024 * 1024, max_pages=10, max_text_bytes=4096, max_seconds=15)
        with self.assertRaisesRegex(ParseError, "result_directory_symlink_not_allowed"):
            parse_pdf(self.pdf, self.root, limits)
        self.assertEqual(list(external.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
