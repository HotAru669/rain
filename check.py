"""Contributor verification: preflight, dependency audit, compile and tests.

Runs the same checks locally that CI runs on every pull request, so a green
local run predicts a green CI run. Standard library only, no network access.
"""

import ast
import subprocess
import sys
from pathlib import Path

REQUIRED_PYTHON = (3, 10)
REQUIRED_ZONE = "Europe/Moscow"  # exercised by the test suite
ROOT = Path(__file__).resolve().parent


def python_version_problem():
    if sys.version_info < REQUIRED_PYTHON:
        need = ".".join(str(part) for part in REQUIRED_PYTHON)
        return "Python {}+ is required; this is {}".format(need, sys.version.split()[0])
    return None


def platform_problem():
    try:
        import fcntl  # noqa: F401
    except ImportError:
        return ("watch.py needs POSIX fcntl file locking; on Windows run "
                "inside WSL as documented in README.md")
    return None


def timezone_problem():
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        return "the standard-library zoneinfo module is unavailable"
    try:
        ZoneInfo(REQUIRED_ZONE)
    except Exception:
        return ("the IANA time-zone database is unavailable (zoneinfo could "
                "not load {}); install the OS tzdata package".format(REQUIRED_ZONE))
    return None


def python_files():
    return sorted(path for path in ROOT.glob("*.py") if path.is_file())


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".", 1)[0])
    return names


def third_party_imports(files, local_names):
    problems = []
    for path in files:
        for name in sorted(imported_modules(path)):
            if name not in sys.stdlib_module_names and name not in local_names:
                problems.append("{}: {} is not in the standard library".format(path.name, name))
    return problems


def compile_problems(files):
    problems = []
    for path in files:
        try:
            compile(path.read_text(encoding="utf-8"), str(path), "exec")
        except SyntaxError as error:
            problems.append("{}: {}".format(path.name, error))
    return problems


def run_tests():
    command = [sys.executable, "-B", "-m", "unittest", "discover", "-v"]
    print("$ " + " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=str(ROOT))
    return completed.returncode == 0


def report(label, problems):
    if problems is None:
        problems = []
    elif isinstance(problems, str):
        problems = [problems]
    if problems:
        print("[FAIL] " + label)
        for problem in problems:
            print("       " + problem)
        return False
    print("[ok]   " + label)
    return True


def main():
    files = python_files()
    local_names = {path.stem for path in files}
    results = [
        report("Python {}+ ({})".format(".".join(map(str, REQUIRED_PYTHON)),
                                        sys.version.split()[0]),
               python_version_problem()),
        report("POSIX platform (fcntl file locking)", platform_problem()),
        report("IANA time-zone database ({})".format(REQUIRED_ZONE), timezone_problem()),
        report("standard-library-only imports ({} files)".format(len(files)),
               third_party_imports(files, local_names)),
        report("syntax ({} files)".format(len(files)), compile_problems(files)),
    ]
    if not all(results):
        print("check: environment or source problems found; fix them before running tests")
        return 1
    if not report("unit tests (python -B -m unittest discover -v)", [] if run_tests() else ["unittest discover failed"]):
        return 1
    print("check: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
