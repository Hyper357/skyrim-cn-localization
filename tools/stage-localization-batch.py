#!/usr/bin/env python3
"""Stage versioned Skyrim plugin translations from a JSON spec.

The script only reads live plugins and writes Spriggit YAML plus translated
plugin files under a work directory. Applying the staged plugins is a separate
step handled by apply-spriggit-translation.ps1, which performs backups and
round-trip verification before touching the live mod.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def safe_name(value: str) -> str:
    return re.sub(r"[\\/:*?\"<>|]", "_", value)


def run(command: list[str], timeout: int, log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}")


def counts(report: Path) -> tuple[int, int, int]:
    translated = unmatched = already = 0
    with report.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            status = row.get("status", "")
            if status == "translated":
                translated += 1
            elif status == "unmatched":
                unmatched += 1
            elif status == "already_chinese":
                already += 1
    return translated, unmatched, already


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--out-root", required=True, type=Path)
    ap.add_argument("--spriggit", default="spriggit", help="Spriggit executable or PATH command")
    ap.add_argument(
        "--translator",
        default=str(Path(__file__).with_name("spriggit_dictionary_translate.py")),
        help="Dictionary translator script; defaults to the copy beside this script",
    )
    ap.add_argument("--dictionary", action="append", required=True, type=Path)
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    args.out_root.mkdir(parents=True, exist_ok=True)
    serial_root = args.out_root / "spriggit"
    translated_root = args.out_root / "translated-yaml"
    plugin_root = args.out_root / "staged-plugins"
    log_root = args.out_root / "logs"
    for root in (serial_root, translated_root, plugin_root):
        root.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, str]] = []
    for item in spec:
        mod_name = item["mod_name"]
        original = Path(item["original"])
        plugin_name = original.name
        label = safe_name(f"{mod_name}__{plugin_name}")
        serial = serial_root / label
        translated = translated_root / label
        staged = plugin_root / plugin_name
        report = args.out_root / "reports" / f"{label}.csv"
        conflicts = args.out_root / "reports" / f"{label}-conflicts.json"
        try:
            if not original.is_file():
                raise RuntimeError(f"original plugin missing: {original}")
            if serial.exists():
                shutil.rmtree(serial)
            if translated.exists():
                shutil.rmtree(translated)
            if staged.exists():
                staged.unlink()

            run([args.spriggit, "serialize", "-i", str(original), "-o", str(serial), "-g", "SkyrimSE", "-p", "Spriggit.Yaml", "-v", "0.40.0", "-c", "-u"], args.timeout, log_root / f"{label}-serialize.log")
            command = [sys.executable, args.translator, "--input-root", str(serial), "--output-root", str(translated), "--report", str(report), "--conflicts", str(conflicts)]
            for dictionary in args.dictionary:
                command.extend(["--dictionary", str(dictionary)])
            for eet in item.get("eet", []):
                command.extend(["--eet-dictionary", eet])
            run(command, args.timeout, log_root / f"{label}-translate.log")
            # ErrorOnUnknown (-u) is a serialize-side safety check; deserialize
            # reads package metadata from spriggit-meta.json and should not be
            # given that flag.
            run([args.spriggit, "deserialize", "-i", str(translated), "-o", str(staged), "-p", "Spriggit.Yaml", "-v", "0.40.0"], args.timeout, log_root / f"{label}-deserialize.log")
            translated_count, unmatched_count, already_count = counts(report)
            results.append({"ModName": mod_name, "OriginalPlugin": str(original), "TranslatedPlugin": str(staged), "Status": "STAGED", "Translated": str(translated_count), "Unmatched": str(unmatched_count), "AlreadyChinese": str(already_count), "Report": str(report)})
        except Exception as exc:
            results.append({"ModName": mod_name, "OriginalPlugin": str(original), "TranslatedPlugin": str(staged), "Status": "FAILED", "Translated": "", "Unmatched": "", "AlreadyChinese": "", "Report": str(report), "Detail": str(exc)})

    manifest = args.out_root / "manifest.csv"
    with manifest.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["ModName", "OriginalPlugin", "TranslatedPlugin", "Status", "Translated", "Unmatched", "AlreadyChinese", "Report", "Detail"])
        writer.writeheader()
        writer.writerows(results)
    print(f"MANIFEST={manifest}")
    for row in results:
        print(json.dumps(row, ensure_ascii=False))
    return 0 if all(row["Status"] == "STAGED" for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
