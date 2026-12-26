# Contributing

## Environment

Python 3.10+ on a Unix-like system with the IANA time-zone database available. On Windows, run inside WSL; native Windows is not supported (the watch database uses POSIX `fcntl` file locking). No third-party Python packages and no paid services are required, and none may be added: the project is standard-library only.

## Verify before sending changes

Run the same verification CI runs on every pull request:

```sh
python3 -B check.py
```

`check.py` reports each step and exits non-zero on the first failing area:

1. environment preflight (Python version, POSIX platform, IANA time zones);
2. standard-library-only import audit across every `*.py` module;
3. syntax check of all files;
4. the full test suite (`python -B -m unittest discover -v`, fake clock and faked network endpoints).

A green local run should be green in CI; the workflow (`.github/workflows/tests.yml`) invokes the same `check.py` on CPython 3.10, 3.12 and 3.14.

## Expectations for changes

- Keep the standard-library-only promise; the import audit fails otherwise.
- Add or update unittest coverage for behavior changes; keep tests free of network, secrets and wall-clock dependence.
- Do not weaken the privacy and storage rules documented in README.md (rounded coordinates, explicit watch consent, no retained one-time requests).
