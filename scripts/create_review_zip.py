"""Create a sanitized competition review ZIP excluding .env, secrets, and build/test caches."""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "twiggy-genie-review.zip"

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".next",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "test-results",
    "playwright-report",
    "htmlcov",
    "dist",
    "build",
    "out",
    ".vscode",
    ".idea",
}

EXCLUDED_EXTENSIONS = {".zip", ".pyc", ".pyo", ".log", ".pem", ".key", ".crt"}


def is_excluded(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in EXCLUDED_DIRS:
            return True
    name = rel_path.name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if rel_path.suffix.lower() in EXCLUDED_EXTENSIONS:
        return True
    return False


def build_archive(output_path: Path = DEFAULT_OUT) -> Path:
    if output_path.exists():
        output_path.unlink()

    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(ROOT.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(ROOT)
            if is_excluded(rel):
                continue
            zf.write(item, rel.as_posix())

    # Explicitly verify .env is absent
    with zipfile.ZipFile(output_path, "r") as zf:
        names = zf.namelist()
        forbidden = [
            n
            for n in names
            if Path(n).name == ".env"
            or (Path(n).name.startswith(".env.") and Path(n).name != ".env.example")
        ]
        if forbidden:
            raise RuntimeError(f"Forbidden secret files found in archive: {forbidden}")
    return output_path


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_OUT
    archive = build_archive(out)
    with zipfile.ZipFile(archive, "r") as zf:
        print(f"Created sanitized archive {archive} ({len(zf.namelist())} files; .env excluded=True)")
