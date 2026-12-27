import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import check


class ImportAudit(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def write(self, name, source):
        path = Path(self.temp.name) / name
        path.write_text(source, encoding="utf-8")
        return path

    def test_stdlib_and_local_imports_are_accepted(self):
        path = self.write("sample.py",
                          "import json\n"
                          "from urllib.parse import urlencode\n"
                          "import sibling\n")
        self.assertEqual(check.third_party_imports([path], {"sibling"}), [])

    def test_third_party_import_is_flagged(self):
        path = self.write("sample.py", "import requests\n")
        problems = check.third_party_imports([path], set())
        self.assertEqual(len(problems), 1)
        self.assertIn("requests", problems[0])
        self.assertIn("sample.py", problems[0])

    def test_third_party_from_import_is_flagged(self):
        path = self.write("sample.py", "from yaml import safe_load\n")
        problems = check.third_party_imports([path], set())
        self.assertEqual(len(problems), 1)
        self.assertIn("yaml", problems[0])

    def test_relative_import_is_ignored(self):
        path = self.write("sample.py", "from . import helpers\n")
        self.assertEqual(check.third_party_imports([path], set()), [])

    def test_repository_modules_have_no_third_party_imports(self):
        files = check.python_files()
        local_names = {path.stem for path in files}
        self.assertEqual(check.third_party_imports(files, local_names), [])


class CompileCheck(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_valid_file_passes(self):
        path = Path(self.temp.name) / "valid.py"
        path.write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(check.compile_problems([path]), [])

    def test_syntax_error_is_reported(self):
        path = Path(self.temp.name) / "broken.py"
        path.write_text("def broken(:\n", encoding="utf-8")
        problems = check.compile_problems([path])
        self.assertEqual(len(problems), 1)
        self.assertIn("broken.py", problems[0])
        self.assertIn("SyntaxError", problems[0])
        self.assertIn("line 1", problems[0])

    def test_invalid_utf8_is_reported(self):
        path = Path(self.temp.name) / "latin.py"
        path.write_bytes(b"s = 'caf\xe9'\n")
        problems = check.compile_problems([path])
        self.assertEqual(len(problems), 1)
        self.assertIn("latin.py", problems[0])
        self.assertIn("UnicodeDecodeError", problems[0])


class FailureDiagnostics(unittest.TestCase):
    """End-to-end: an unparsable file must produce a [FAIL] line, not a traceback."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = io.StringIO()

    def check_main(self, name, data):
        (self.root / name).write_bytes(data)
        with mock.patch.object(check, "ROOT", self.root), contextlib.redirect_stdout(self.output):
            return check.main()

    def test_syntax_error_fails_with_report(self):
        code = self.check_main("broken.py", b"def broken(:\n")
        text = self.output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] syntax (1 files)", text)
        self.assertIn("broken.py: SyntaxError", text)
        self.assertIn("standard-library-only imports", text)

    def test_invalid_utf8_fails_with_report(self):
        code = self.check_main("bad.py", b"x = '\xff\xfe'\n")
        text = self.output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] syntax (1 files)", text)
        self.assertIn("bad.py: UnicodeDecodeError", text)

    def test_unparsable_file_is_not_silently_audited(self):
        code = self.check_main("broken.py", b"import requests\ndef broken(:\n")
        text = self.output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] standard-library-only imports (1 files)", text)
        self.assertIn("broken.py: not audited, cannot be parsed", text)


class EnvironmentChecks(unittest.TestCase):
    def test_current_interpreter_meets_required_python(self):
        self.assertIsNone(check.python_version_problem())

    def test_repository_files_discovered(self):
        names = {path.name for path in check.python_files()}
        for expected in ("bot.py", "forecast.py", "watch.py", "test_bot.py"):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
