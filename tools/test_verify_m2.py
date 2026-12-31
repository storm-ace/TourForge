"""Small synthetic fixtures for the pinned package reader. No vendor files."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

import verify_m2 as checker


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.blob = b"synthetic test content"
        meta = {"pid": "2085", "name": "JBL TOUR ONE M2", "firmware": {
            "version": "6.8.0", "bin": checker.BINARY,
            "md5": hashlib.md5(self.blob, usedforsecurity=False).hexdigest(),
        }}
        self.files = {checker.BINARY: self.blob, checker.CONFIG: json.dumps(meta).encode()}
        for name, data in self.files.items():
            (self.root / name).write_bytes(data)
        pins = {k: (len(v), hashlib.sha256(v).hexdigest()) for k, v in self.files.items()}
        override = patch.object(checker, "FILES", pins)
        override.start()
        self.addCleanup(override.stop)

    def archive(self, names):
        path = self.root / "example.zip"
        with zipfile.ZipFile(path, "w") as archive:
            for name in names:
                archive.writestr(checker.STEM + "/" + name, self.files[name])
        return path

    def test_folder_and_zip(self):
        archive = self.archive(list(self.files))
        with contextlib.redirect_stdout(io.StringIO()):
            for path in (self.root, archive):
                self.assertEqual(checker.read_stock(path), self.blob)
        self.assertFalse((self.root / checker.STEM).exists())

    def test_duplicate_or_missing(self):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", "Duplicate name", UserWarning)
            for names in ([checker.CONFIG], [*self.files, checker.CONFIG]):
                with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
                    checker.read_stock(self.archive(names))

    def test_tampering(self):
        for name in self.files:
            original = self.files[name]
            altered = b"!" + original[1:]
            self.files[name] = altered
            (self.root / name).write_bytes(altered)
            for path in (self.root, self.archive(list(self.files))):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    checker.read_stock(path)
            self.files[name] = original
            (self.root / name).write_bytes(original)

    def test_missing_and_truncated_files(self):
        data = self.root / checker.BINARY
        data.unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            checker.read_stock(self.root)
        data.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "Unexpected size"):
            checker.read_stock(self.root)

    def test_bad_wrapper(self):
        for payload in (b"", b"bad!", b"\\xff" * 4, b"\\xff" * 8):
            with self.assertRaises(ValueError):
                checker.inspect(payload)
