#!/usr/bin/env python3
"""Reject oversized text files before building a release; skip binary files."""
from pathlib import Path
import argparse

def violations(root: Path):
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        if set(p.relative_to(root).parts) & {".git", "__pycache__", ".venv", "node_modules", "secrets", "data", "backups", "offline"}:
            continue
        if p.name == ".env":
            continue
        with p.open("rb") as f:
            # Binary archives/images have no meaningful line count.
            head = f.read(8192)
        if b"\x00" in head or p.suffix.lower() in {".whl", ".run", ".zip", ".gz", ".tar", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".pyc", ".pdf"}:
            continue
        try:
            count = len(p.read_text(encoding="utf-8").splitlines())
        except UnicodeDecodeError:
            continue
        limit = 300 if p.name.lower() == "agents.md" else 500 if p.suffix.lower() == ".md" else 1000
        if count > limit:
            yield p.relative_to(root), count, limit

def main():
    args = argparse.ArgumentParser()
    args.add_argument("root", nargs="?", default=str(Path(__file__).resolve().parents[1]))
    errors = list(violations(Path(args.parse_args().root).resolve()))
    for path, count, limit in errors:
        print(f"{path}: {count} > {limit}")
    if errors:
        raise SystemExit(1)
    print("File line limits: PASS")

if __name__ == "__main__":
    main()
