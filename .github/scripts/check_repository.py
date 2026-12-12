"""Repository hygiene checks for CI (standard library only).

Usage (from the repository root):  python .github/scripts/check_repository.py

Fails on: tracked files that must never be committed (.env, caches, bytecode, keys), files above GitHub's size
limit, credential patterns, absolute user-specific local paths, missing runtime datasets / assets, and
.env.example entries that are not read anywhere in the backend or that carry a value for a secret.
"""
import os
import re
import subprocess
import sys

ROOT = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True).stdout.strip()
TRACKED = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
TRACKED = [f for f in TRACKED if f]

FORBIDDEN = [
    (re.compile(r"(^|/)\.env($|\.(?!example$))"), "environment file with real settings"),
    (re.compile(r"(^|/)__pycache__/|\.py[cod]$"), "Python bytecode"),
    (re.compile(r"^Backend/data/cache/"), "runtime cache"),
    (re.compile(r"\.(pem|key|p12|pfx)$"), "private key / certificate"),
    (re.compile(r"(^|/)(\.venv|venv|node_modules|\.claude|\.idea|\.vscode)/"), "local environment / tool state"),
    (re.compile(r"(^|/)(Thumbs\.db|desktop\.ini|\.DS_Store)$"), "OS metadata"),
]
SECRETS = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:ant-)?[A-Za-z0-9_-]{20,}"
    r"|AIza[0-9A-Za-z_-]{35}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[A-Za-z0-9_.-]+|/home/[a-z][a-z0-9_-]*/|/Users/[A-Za-z][A-Za-z0-9_-]*/")
BINARY = re.compile(r"\.(png|jpg|jpeg|gif|pdf|npz|pkl|woff2?|ico)$", re.I)
REQUIRED = [
    "Backend/main.py", "Backend/requirements.txt", "Backend/requirements-dev.txt", "Backend/constraints.txt",
    "Backend/data/coastline/land_50m_indian_ocean.json", "Backend/data/bathymetry/gebco2020_indian_ocean.npz",
    "Backend/data/vessel_profiles.json", "Backend/data/demo_cyclones.json",
    "Frontend/index.html", "Frontend/vendor/leaflet.js", "Frontend/vendor/leaflet.css", "Frontend/vendor/tailwind.js",
    ".env.example", "README.md", "THIRD_PARTY_NOTICES.md",
]
SECRET_SETTINGS = {"OPEN_METEO_API_KEY", "MAPTILER_API_KEY", "VARUNA_ADMIN_TOKEN"}
MAX_BYTES, WARN_BYTES = 95 * 1024 * 1024, 50 * 1024 * 1024


def main():
    errors = []
    tracked = set(TRACKED)
    for rel in TRACKED:
        for pattern, why in FORBIDDEN:
            if pattern.search(rel):
                errors.append(f"{rel}: must not be tracked ({why})")
        path = os.path.join(ROOT, rel)
        if not os.path.isfile(path):
            continue
        size = os.path.getsize(path)
        if size > MAX_BYTES:
            errors.append(f"{rel}: {size / 2**20:.1f} MB exceeds GitHub's file size limit")
        elif size > WARN_BYTES:
            print(f"::warning file={rel}::{size / 2**20:.1f} MB (GitHub warns above 50 MB)")
        if BINARY.search(rel):
            continue
        with open(path, encoding="utf-8", errors="ignore") as f:
            for n, line in enumerate(f, 1):
                if SECRETS.search(line):
                    errors.append(f"{rel}:{n}: credential-like string")
                if LOCAL_PATH.search(line):
                    errors.append(f"{rel}:{n}: user-specific absolute path")
    for rel in REQUIRED:
        if rel not in tracked:
            errors.append(f"{rel}: required file is not tracked")

    backend_code = "".join(open(os.path.join(ROOT, rel), encoding="utf-8").read()
                           for rel in TRACKED if rel.startswith("Backend/") and rel.endswith(".py"))
    for n, line in enumerate(open(os.path.join(ROOT, ".env.example"), encoding="utf-8"), 1):
        m = re.match(r"^\s*#?\s*([A-Z][A-Z0-9_]+)=(.*)$", line)
        if not m:
            continue
        key, value = m.group(1), m.group(2).split(" #", 1)[0].strip()
        if key not in backend_code:
            errors.append(f".env.example:{n}: {key} is not read anywhere in Backend/")
        if key in SECRET_SETTINGS and value:
            errors.append(f".env.example:{n}: {key} must be empty in the template")

    for e in errors:
        print(f"::error::{e}")
    print(f"checked {len(TRACKED)} tracked files: {len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
