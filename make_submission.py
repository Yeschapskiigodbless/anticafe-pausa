from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import hashlib
import sys

base = Path.cwd()
destination = base.parent / "anticafe_site_submission_20261215.zip"

required = [
    "app",
    "migrations",
    "tests",
    "run.py",
    "requirements.txt",
    "requirements-dev.txt",
    "README.md",
    ".env.example",
]

for item in required:
    if not (base / item).exists():
        print("MISSING REQUIRED ITEM:", item)
        sys.exit(1)

excluded_parts = {
    ".venv", "venv", "__pycache__", ".pytest_cache",
    ".git", ".idea", ".vscode", "node_modules",
    "instance", "build", "dist"
}
excluded_suffixes = {
    ".pyc", ".pyo", ".bak", ".dump", ".db",
    ".sqlite", ".sqlite3", ".log", ".zip"
}
excluded_names = {".env"}

files = []

for item in required:
    path = base / item

    if path.is_file():
        candidates = [path]
    else:
        candidates = list(path.rglob("*"))

    for file in candidates:
        if not file.is_file():
            continue

        relative = file.relative_to(base)
        parts = set(relative.parts)

        if parts & excluded_parts:
            continue
        if file.name in excluded_names:
            continue
        if file.suffix.lower() in excluded_suffixes:
            continue
        if ".backup_" in file.name:
            continue
        if file.name.endswith(".bak"):
            continue

        files.append(file)

files = sorted(set(files))

if not files:
    print("ERROR: no files to package")
    sys.exit(1)

with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
    for file in files:
        archive.write(file, file.relative_to(base))

with ZipFile(destination, "r") as archive:
    bad = archive.testzip()
    names = archive.namelist()

    if bad:
        print("ZIP TEST FAILED:", bad)
        sys.exit(1)

    forbidden = [
        name for name in names
        if name == ".env"
        or name.endswith(".db")
        or name.endswith(".dump")
        or name.endswith(".bak")
        or "__pycache__" in name
        or ".venv/" in name
    ]

    if forbidden:
        print("FORBIDDEN FILES:", forbidden)
        sys.exit(1)

    for essential in [
        "app/__init__.py",
        "run.py",
        "requirements.txt",
        "README.md",
        ".env.example",
        "migrations/env.py",
        "tests/test_core.py",
        "tests/test_auth.py",
    ]:
        if essential not in names:
            print("MISSING FROM ZIP:", essential)
            sys.exit(1)

digest = hashlib.sha256(destination.read_bytes()).hexdigest()

print("PACKAGE CREATED:", destination)
print("FILES:", len(files))
print("SIZE:", destination.stat().st_size, "bytes")
print("SHA256:", digest)
print("ZIP INTEGRITY: OK")
print("SECRET FILES: NOT INCLUDED")
