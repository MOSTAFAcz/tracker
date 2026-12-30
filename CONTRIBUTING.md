# Contributing

Thanks for considering a contribution.

## Setup

```bash
git clone https://github.com/MOSTAFAcz/tracker.git
cd tracker
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -e ".[web,dev]"
```

## Checks

```bash
python -m pytest -q
tracker doctor
```

CI runs tests on Linux/macOS/Windows across supported Python versions.

## Guidelines

- Keep it local-first and privacy-friendly (no telemetry/cloud).
- Prefer small, focused changes.
- Add/update tests for behavior changes.
- For new OS/compositor backends, include a short note in the README support table.

## Reporting issues

Please include: OS + version, desktop environment/compositor (for Linux), Python version, `tracker doctor` output, and steps to reproduce.
