#!/usr/bin/env python3
"""Validate the portable project package without touching a Skyrim install."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


WINDOWS_PATH = re.compile(r"(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|\\\\[a-z0-9_.-]+\\)")
FORBIDDEN_TEXT = (".nexus_api_key", "nexus_api_key", "authorization: bearer", "gho_")
DSD_REQUIRED = {"form_id", "type", "original", "string", "status"}


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = ap.parse_args()
    root = args.root.resolve()
    errors: list[str] = []
    json_count = 0

    for path in root.rglob("*"):
        if not path.is_file() or ".git" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if path.suffix.lower() == ".json":
            json_count += 1
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except Exception as exc:
                fail(errors, f"invalid JSON: {rel}: {exc}")
                continue
            if "/dsd/" in f"/{rel.lower()}/":
                if not isinstance(data, list):
                    fail(errors, f"DSD must be a list: {rel}")
                else:
                    for index, entry in enumerate(data):
                        if not isinstance(entry, dict) or not DSD_REQUIRED.issubset(entry):
                            fail(errors, f"DSD entry missing required fields: {rel}#{index}")
                        elif not any("\u3400" <= ch <= "\u9fff" for ch in str(entry["string"])):
                            fail(errors, f"DSD result has no CJK text: {rel}#{index}")
        if path.resolve() == Path(__file__).resolve():
            continue
        if path.suffix.lower() in {".md", ".json", ".csv", ".py", ".ps1", ".sh", ".txt"}:
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                continue
            for marker in FORBIDDEN_TEXT:
                if marker.lower() in text.lower():
                    fail(errors, f"possible secret in {rel}: {marker}")
            if WINDOWS_PATH.search(text):
                fail(errors, f"machine-specific absolute path in {rel}")

    for required in ("README.md", "LICENSE", ".gitignore", "docs/version-matching.md", "tools/generate-dsd-from-spriggit.py"):
        if not (root / required).is_file():
            fail(errors, f"missing required file: {required}")

    if errors:
        print(f"FAILED: {len(errors)} issue(s)", file=sys.stderr)
        for item in errors:
            print(f"- {item}", file=sys.stderr)
        return 1
    print(f"OK: {json_count} JSON file(s) parsed; no machine paths or credentials found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
