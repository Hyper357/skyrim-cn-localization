#!/usr/bin/env python3
"""Convert xTranslator SSU9 SST dictionaries into DSD JSON.

This only reads SST dictionaries and writes a separate DSD overlay.  It never
modifies an ESP/ESM/ESL.  SSU8 custom-text dictionaries are intentionally not
accepted here because their payload layout is different from ESP SST data.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
from pathlib import Path


CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
MAGIC_TO_VERSION = {
    b"SSU2": 1,
    b"SSU3": 2,
    b"SSU4": 3,
    b"SSU5": 4,
    b"SSU6": 5,
    b"SSU7": 6,
    b"SSU8": 7,
    b"SSU9": 8,
}


def read_i32(data: bytes, pos: int) -> tuple[int, int]:
    if pos + 4 > len(data):
        raise ValueError("truncated int32")
    return struct.unpack_from("<i", data, pos)[0], pos + 4


def read_string(data: bytes, pos: int) -> tuple[str, int]:
    size, pos = read_i32(data, pos)
    if size < 0 or size % 2 or pos + size > len(data):
        raise ValueError(f"invalid UTF-16 string size {size} at {pos}")
    return data[pos : pos + size].decode("utf-16le", errors="strict"), pos + size


def parse_sst(path: Path) -> tuple[int, list[str], list[dict[str, object]]]:
    data = path.read_bytes()
    if len(data) < 5:
        raise ValueError("file is too short")
    version = MAGIC_TO_VERSION.get(data[:4])
    if version != 8:
        raise ValueError(f"expected SSU9 ESP dictionary, found {data[:4]!r}")

    pos = 5  # header + v4 flag byte
    master_count, pos = read_i32(data, pos)
    masters: list[str] = []
    for _ in range(master_count):
        value, pos = read_string(data, pos)
        masters.append(value)

    colab_count, pos = read_i32(data, pos)
    for _ in range(colab_count):
        _, pos = read_i32(data, pos)
        _, pos = read_string(data, pos)

    entries: list[dict[str, object]] = []
    while pos < len(data):
        if pos + 1 > len(data):
            raise ValueError("truncated list index")
        list_index = data[pos]
        pos += 1
        str_id, pos = read_i32(data, pos)
        if pos + 4 + 4 + 4 + 2 + 2 + 4 + 1 + 1 > len(data):
            raise ValueError("truncated SST record pointer")
        form_id = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        record = data[pos : pos + 4].rstrip(b"\0").decode("ascii", errors="replace")
        pos += 4
        field = data[pos : pos + 4].rstrip(b"\0").decode("ascii", errors="replace")
        pos += 4
        index = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        index_max = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        record_hash = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        colab_id = data[pos]
        pos += 1
        params = data[pos]
        pos += 1
        source, pos = read_string(data, pos)
        translation, pos = read_string(data, pos)
        entries.append(
            {
                "list_index": list_index,
                "str_id": str_id,
                "form_id": form_id,
                "record": record,
                "field": field,
                "index": index,
                "index_max": index_max,
                "record_hash": record_hash,
                "colab_id": colab_id,
                "params": params,
                "source": source,
                "translation": translation,
            }
        )
    return version, masters, entries


def dsd_type(entry: dict[str, object]) -> str | None:
    record = str(entry["record"])
    field = str(entry["field"])
    if not record or not field or record == "TES4":
        return None
    return f"{record} {field}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sst", type=Path, required=True)
    parser.add_argument("--plugin", required=True)
    parser.add_argument("--master-index", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    version, masters, entries = parse_sst(args.sst)
    owner = args.master_index
    candidates: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []

    for entry in entries:
        source = str(entry["source"])
        translation = str(entry["translation"])
        typ = dsd_type(entry)
        actual_prefix = int(entry["form_id"]) >> 24
        if typ is None:
            skipped.append({"reason": "unsupported_record", **entry})
            continue
        if actual_prefix != owner:
            skipped.append({"reason": "master_record", **entry})
            continue
        if not source or not translation or source == translation:
            skipped.append({"reason": "empty_or_same", **entry})
            continue
        if CJK_RE.search(source):
            skipped.append({"reason": "source_already_cjk", **entry})
            continue
        if not CJK_RE.search(translation):
            skipped.append({"reason": "translation_not_cjk", **entry})
            continue
        generated = {
            "editor_id": "null",
            "form_id": f"{owner:02X}{int(entry['form_id']) & 0xFFFFFF:06X}|{args.plugin}",
            "type": typ,
            "original": source,
            "string": translation,
            "status": "TranslationComplete",
        }
        if int(entry["index_max"]) or int(entry["index"]):
            generated["index"] = int(entry["index"])
        candidates.append(generated)

    grouped: dict[tuple[str, str, int | None], list[dict[str, object]]] = {}
    for item in candidates:
        key = (str(item["form_id"]), str(item["type"]), item.get("index"))
        grouped.setdefault(key, []).append(item)

    conflicts: list[dict[str, object]] = []
    unique: list[dict[str, object]] = []
    for key, items in grouped.items():
        translations = {str(item["string"]) for item in items}
        if len(translations) > 1:
            conflicts.append({"key": "|".join(map(str, key)), "items": items})
            continue
        unique.append(items[0])

    unique.sort(key=lambda item: (str(item["form_id"]), str(item["type"]), int(item.get("index", 0))))
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(unique, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")

    with args.report.open("w", newline="", encoding="utf-8") as handle:
        fields = ["reason", "form_id", "record", "field", "index", "source", "translation"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in skipped:
            writer.writerow({field: row.get(field, "") for field in fields})
        for conflict in conflicts:
            writer.writerow({"reason": "conflict", "form_id": conflict["key"]})

    print(json.dumps({
        "sst": str(args.sst),
        "version": version,
        "masters": masters,
        "raw_entries": len(entries),
        "candidates": len(candidates),
        "unique": len(unique),
        "skipped": len(skipped),
        "conflicts": len(conflicts),
        "output": str(args.output_json),
    }, ensure_ascii=False))
    return 0 if not conflicts else 2


if __name__ == "__main__":
    raise SystemExit(main())
