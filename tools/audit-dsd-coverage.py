#!/usr/bin/env python3
"""Audit effective Dynamic String Distributor JSON coverage in an MO2 profile.

Read-only: scans enabled MO2 mods, resolves duplicate virtual paths using the
project's MO2 order convention (first enabled line wins), and writes CSV/JSON
reports. It never edits plugins, modlist.txt, or installed mod files.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter, defaultdict
from pathlib import Path


def is_cjk(value: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in value)


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8-sig").splitlines()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mo2", type=Path, required=True)
    ap.add_argument("--profile", default="Default")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    mods_dir = args.mo2 / "mods"
    profile_dir = args.mo2 / "profiles" / args.profile
    modlist_path = profile_dir / "modlist.txt"
    plugins_path = profile_dir / "plugins.txt"
    args.out.mkdir(parents=True, exist_ok=True)

    raw = read_lines(modlist_path)
    mod_names = {p.name for p in mods_dir.iterdir() if p.is_dir()}
    enabled: list[tuple[int, str]] = []
    for order, line in enumerate(raw):
        if len(line) > 1 and line[0] == "+" and line[1:] in mod_names:
            enabled.append((order, line[1:]))

    providers: dict[str, list[dict[str, object]]] = defaultdict(list)
    for order, mod_name in enabled:
        base = mods_dir / mod_name
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(base).as_posix()
            low = rel.lower()
            marker = "skse/plugins/dynamicstringdistributor/"
            if low.startswith(marker) and low.endswith(".json"):
                providers[low].append({
                    "order": order + 1,
                    "mod": mod_name,
                    "path": str(path),
                    "relative": rel,
                })

    winners = {rel: values[0] for rel, values in providers.items()}
    plugin_data: dict[str, dict[str, object]] = {}
    bad_json: list[dict[str, str]] = []
    for rel, provider in winners.items():
        parts = provider["relative"].replace("\\", "/").split("/")
        if len(parts) < 5:
            continue
        plugin = parts[3]
        try:
            data = json.loads(Path(str(provider["path"])).read_text(encoding="utf-8-sig"))
        except Exception as exc:  # keep auditing other files
            bad_json.append({"path": str(provider["path"]), "error": repr(exc)})
            continue
        if not isinstance(data, list):
            continue
        key = plugin.lower()
        row = plugin_data.setdefault(key, {
            "plugin": plugin,
            "entries": 0,
            "cjk_entries": 0,
            "types": Counter(),
            "providers": set(),
            "json_files": 0,
            "paths": [],
        })
        row["json_files"] = int(row["json_files"]) + 1
        row["providers"].add(str(provider["mod"]))
        row["paths"].append(rel)
        for entry in data:
            if not isinstance(entry, dict):
                continue
            row["entries"] = int(row["entries"]) + 1
            value = str(entry.get("string", ""))
            if is_cjk(value):
                row["cjk_entries"] = int(row["cjk_entries"]) + 1
            row["types"][str(entry.get("type", ""))] += 1

    loaded = []
    for line in read_lines(plugins_path):
        if line.startswith("*"):
            loaded.append(line[1:])

    csv_rows: list[dict[str, object]] = []
    for name in loaded:
        row = plugin_data.get(name.lower())
        if row is None:
            continue
        types = row["types"]
        csv_rows.append({
            "plugin": name,
            "entries": row["entries"],
            "cjk_entries": row["cjk_entries"],
            "json_files": row["json_files"],
            "providers": "; ".join(sorted(row["providers"])),
            "types": ", ".join(f"{k}:{v}" for k, v in types.most_common()),
            "status": "DSD中文覆盖" if row["cjk_entries"] else "DSD存在但未见中文",
        })

    for key, row in sorted(plugin_data.items()):
        if any(item["plugin"].lower() == key for item in csv_rows):
            continue
        types = row["types"]
        csv_rows.append({
            "plugin": row["plugin"],
            "entries": row["entries"],
            "cjk_entries": row["cjk_entries"],
            "json_files": row["json_files"],
            "providers": "; ".join(sorted(row["providers"])),
            "types": ", ".join(f"{k}:{v}" for k, v in types.most_common()),
            "status": "未加载插件" if row["cjk_entries"] else "未加载插件/未见中文",
        })

    with (args.out / "dsd-plugin-coverage.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["plugin", "entries", "cjk_entries", "json_files", "providers", "types", "status"])
        writer.writeheader()
        writer.writerows(csv_rows)

    duplicate_rows = []
    for rel, values in sorted(providers.items()):
        if len(values) > 1:
            duplicate_rows.append({"relative": rel, "providers": values, "winner": values[0]})

    payload = {
        "profile": args.profile,
        "mo2": str(args.mo2),
        "enabled_mod_count": len(enabled),
        "effective_json_count": len(winners),
        "duplicate_virtual_path_count": len(duplicate_rows),
        "duplicate_virtual_paths": duplicate_rows,
        "bad_json": bad_json,
        "plugins": csv_rows,
    }
    (args.out / "dsd-plugin-coverage.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"enabled_mods={len(enabled)} effective_json={len(winners)} duplicates={len(duplicate_rows)}")
    print(f"loaded_or_present_plugins={len(csv_rows)} bad_json={len(bad_json)}")
    try:
        for row in sorted(csv_rows, key=lambda item: (-int(item["cjk_entries"]), str(item["plugin"]).lower())):
            print(f"{row['plugin']}\t{row['entries']}\t{row['cjk_entries']}\t{row['status']}\t{row['providers']}")
    except OSError:
        # Allow callers such as PowerShell Select-Object to close stdout early.
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
