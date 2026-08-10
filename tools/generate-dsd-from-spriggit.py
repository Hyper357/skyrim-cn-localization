#!/usr/bin/env python3
"""Generate DSD JSON from a translated Spriggit tree without writing a plugin.

This is deliberately limited to text fields whose DSD record types are known.
The source and translated trees must have the same Spriggit file layout; fields
are paired by occurrence within each YAML file, so a target value can never be
attached to a different record by a dictionary collision.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

from spriggit_dictionary_translate import decode_scalar, folded_block


ZH_RE = re.compile(r"[\u3400-\u9fff]")
FORM_RE = re.compile(r"^FormKey:\s*([0-9A-Fa-f]+):(.+?)\s*$")
EDITOR_RE = re.compile(r"^EditorID:\s*(.*)$")
KEY_RE = re.compile(r"^(?P<indent>\s*)(?:-\s*)?(?P<key>[A-Za-z][A-Za-z0-9_]*):(?:\s*.*)?$")


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def folded_value(lines: list[str], value_line: int, value_indent: int) -> tuple[str | None, int]:
    """Return a YAML scalar value and number of consumed lines."""
    raw = lines[value_line].rstrip("\r\n")
    rest = raw[value_indent + len("Value:") :].strip()
    scalar = decode_scalar(rest)
    if scalar is not None:
        return scalar, 1
    if rest not in {">-", ">", "|", "|-", "|+", ">+"}:
        return None, 1
    block: list[str] = []
    j = value_line + 1
    while j < len(lines):
        candidate = lines[j].rstrip("\r\n")
        if candidate.strip() and indent_of(candidate) <= value_indent:
            break
        block.append(candidate)
        j += 1
    return folded_block(block, value_indent), j - value_line


def nearest_key(lines: list[str], at: int, target_indent: int) -> str | None:
    for j in range(at - 1, -1, -1):
        m = KEY_RE.match(lines[j].rstrip("\r\n"))
        if m and len(m.group("indent")) < target_indent:
            return m.group("key")
    return None


def record_meta(lines: list[str]) -> tuple[str, str | None, str]:
    form_key = ""
    editor_id: str | None = None
    for line in lines[:20]:
        fm = FORM_RE.match(line)
        if fm and not form_key:
            form_key = f"{fm.group(1).upper()}:{fm.group(2)}"
        em = EDITOR_RE.match(line)
        if em and editor_id is None:
            editor_id = em.group(1).strip() or None
    return form_key, editor_id, form_key.rsplit(":", 1)[-1]


def extract_fields(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    form_key, editor_id, plugin = record_meta(lines)
    fields: list[dict[str, object]] = []
    i = 0
    while i < len(lines):
        marker = re.match(r"^(?P<indent>\s*)TargetLanguage:\s*English\s*$", lines[i])
        if not marker:
            i += 1
            continue
        target_indent = len(marker.group("indent"))
        value_i = i + 1
        if value_i >= len(lines):
            break
        value_match = re.match(r"^(?P<indent>\s*)Value:\s*", lines[value_i])
        if not value_match or len(value_match.group("indent")) != target_indent:
            i += 1
            continue
        value, consumed = folded_value(lines, value_i, target_indent)
        fields.append(
            {
                "form_key": form_key,
                "editor_id": editor_id,
                "plugin": plugin,
                "key": nearest_key(lines, i, target_indent),
                "value": value,
                "line": i + 1,
                "response_number": response_number_before(lines, i),
                "menu_index": menu_index_before(lines, i),
                "list_index": list_index_before(lines, i),
                "entry_ordinal": entry_ordinal_before(lines, i),
            }
        )
        i = value_i + consumed
    return fields


def response_number_before(lines: list[str], at: int) -> int | None:
    for j in range(at - 1, -1, -1):
        m = re.match(r"^\s*ResponseNumber:\s*(\d+)\s*$", lines[j])
        if m:
            return int(m.group(1))
        if lines[j].startswith("FormKey:"):
            break
    return None


def menu_index_before(lines: list[str], at: int) -> int | None:
    # MenuButtons entries are the only supported list whose text is indexed.
    # The list item itself is written as "- Text:" at the record indentation.
    if not any(line.startswith("MenuButtons:") for line in lines[:at]):
        return None
    count = 0
    last_menu = -1
    for j, line in enumerate(lines[:at]):
        if line.startswith("MenuButtons:"):
            last_menu = j
            count = 0
        elif last_menu >= 0 and re.match(r"^-\s+Text:\s*$", line):
            count += 1
    if last_menu < 0:
        return None
    return max(0, count - 1)


def list_index_before(lines: list[str], at: int) -> int | None:
    for j in range(at - 1, -1, -1):
        m = re.match(r"^\s*-\s+Index:\s*(\d+)\s*$", lines[j])
        if m:
            return int(m.group(1))
        if lines[j].startswith("FormKey:"):
            break
    return None


def entry_ordinal_before(lines: list[str], at: int) -> int:
    stage_line = -1
    for j in range(at - 1, -1, -1):
        if re.match(r"^\s*-\s+Index:\s*\d+\s*$", lines[j]):
            stage_line = j
            break
        if lines[j].startswith("FormKey:"):
            break
    if stage_line < 0:
        return 0
    return sum(1 for line in lines[stage_line + 1 : at] if re.match(r"^\s*Entry:\s*$", line))


def mapping(rel: Path, field: dict[str, object]) -> tuple[str, str | None, int | None] | None:
    top = rel.parts[0] if rel.parts else ""
    key = field.get("key")
    if top == "Books":
        return {"Name": "BOOK FULL", "BookText": "BOOK DESC"}.get(str(key)), field.get("editor_id"), None
    if top == "DialogTopics":
        if "Responses" in rel.parts and key == "Text":
            # Spriggit Text is xEdit NAM1 (Response Text), indexed by
            # ResponseNumber.  Prompt is the separate xEdit RNAM field.
            return "INFO NAM1", None, int(field.get("response_number") or 1)
        if "Responses" in rel.parts and key == "Prompt":
            return "INFO RNAM", None, None
        if "Responses" not in rel.parts and key == "Name":
            return "DIAL FULL", field.get("editor_id"), None
        return None
    if top == "Activators" and key == "ActivateTextOverride":
        return "ACTI RNAM", field.get("editor_id"), None
    if top == "Factions" and key == "Name":
        return "FACT FULL", field.get("editor_id"), None
    if top == "Florae" and key == "ActivateTextOverride":
        return "FLOR RNAM", field.get("editor_id"), None
    if top == "Messages":
        if key == "Name":
            return "MESG FULL", field.get("editor_id"), None
        if key == "Description":
            return "MESG DESC", field.get("editor_id"), None
        if key == "Text" and field.get("menu_index") is not None:
            return "MESG ITXT", field.get("editor_id"), int(field["menu_index"])
        return None
    if top == "Quests" and key == "Name":
        return "QUST FULL", field.get("editor_id"), None
    if top == "Quests" and key == "Entry" and field.get("list_index") is not None:
        return "QUST CNAM", field.get("editor_id"), int(field["list_index"]) + int(field.get("entry_ordinal", 0))
    if top == "Quests" and key == "DisplayText" and field.get("list_index") is not None:
        return "QUST NNAM", field.get("editor_id"), int(field["list_index"])
    # Generic record names/descriptions.  These are all DSD's XXXX FULL/DESC
    # specializations; the exceptions below follow xEdit's actual subrecords.
    signatures = {
        "Activators": "ACTI", "Ammunitions": "AMMO", "Armors": "ARMO", "Florae": "FLOR",
        "Books": "BOOK",
        "Cells": "CELL", "Classes": "CLAS", "Containers": "CONT",
        "Doors": "DOOR", "EnchantedObjects": "ENCH", "Flora": "FLOR",
        "Furniture": "FURN", "Ingredients": "INGR", "Ingestibles": "ALCH", "Keys": "KEYM",
        "Locations": "LCTN", "MagicEffects": "MGEF", "MiscItems": "MISC", "NPCs": "NPC_", "Npcs": "NPC_",
        "ObjectEffects": "ENCH",
        "Perks": "PERK", "Races": "RACE", "Scrolls": "SCRL",
        "Shouts": "SHOU", "Spells": "SPEL", "Statics": "STAT",
        "Trees": "TREE", "Weapons": "WEAP", "Worldspaces": "WRLD", "Quests": "QUST",
        "TextureSets": "TXST", "DialogBranches": "DIAL", "Scenes": "SCEN",
    }
    sig = signatures.get(top)
    if sig and key == "Name":
        return f"{sig} FULL", field.get("editor_id"), None
    if sig and key == "Description":
        if sig == "MGEF":
            return "MGEF DNAM", field.get("editor_id"), None
        if sig == "QUST":
            return "QUST CNAM", field.get("editor_id"), None
        if sig == "BOOK":
            return "BOOK CNAM", field.get("editor_id"), None
        return f"{sig} DESC", field.get("editor_id"), None
    if top in {"NPCs", "Npcs"} and key in {"ShortName", "ShortNameText"}:
        return "NPC_ SHRT", field.get("editor_id"), None
    return None


def form_id(form_key: str, master_index: int, plugin_indices: dict[str, int]) -> str:
    raw, plugin = form_key.split(":", 1)
    index = plugin_indices.get(plugin.lower(), master_index)
    return f"{index:02X}{int(raw, 16):06X}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--original-root", type=Path, required=True)
    ap.add_argument("--translated-root", type=Path, required=True)
    ap.add_argument("--output-json", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--master-index", type=lambda x: int(x, 0), required=True)
    ap.add_argument(
        "--plugin-index",
        action="append",
        default=[],
        metavar="PLUGIN=INDEX",
        help="Override the two-digit source-plugin prefix; may be repeated.",
    )
    ap.add_argument(
        "--exclude-plugin",
        action="append",
        default=[],
        metavar="PLUGIN",
        help="Skip translated fields whose source FormKey belongs to this plugin.",
    )
    ap.add_argument(
        "--exclude-entry",
        action="append",
        default=[],
        metavar="FORM_ID|TYPE",
        help="Skip an exact generated form_id and DSD type; may be repeated.",
    )
    ap.add_argument(
        "--short-plugin",
        action="append",
        default=[],
        metavar="PLUGIN",
        help="Emit ESL/ESL-flagged plugin FormKeys as 0xLOCAL_ID|PLUGIN instead of a two-byte prefix.",
    )
    args = ap.parse_args()
    plugin_indices: dict[str, int] = {}
    for item in args.plugin_index:
        plugin, raw_index = item.split("=", 1)
        plugin_indices[plugin.lower()] = int(raw_index, 0)
    excluded_plugins = {item.lower() for item in args.exclude_plugin}
    excluded_entries = set(args.exclude_entry)
    short_plugins = {item.lower() for item in args.short_plugin}

    entries: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []
    for target_path in sorted(args.translated_root.rglob("*.yaml")):
        rel = target_path.relative_to(args.translated_root)
        # The root RecordData.yaml is plugin metadata, but nested topic
        # RecordData.yaml files contain actual DIAL FULL text and must be
        # included in the DSD pass.
        if rel.parts == ("RecordData.yaml",):
            continue
        source_path = args.original_root / rel
        if not source_path.exists():
            skipped.append({"file": str(rel), "reason": "missing_source_file"})
            continue
        source_fields = extract_fields(source_path)
        target_fields = extract_fields(target_path)
        if len(source_fields) != len(target_fields):
            skipped.append({"file": str(rel), "reason": f"field_count {len(source_fields)} != {len(target_fields)}"})
            continue
        for src, tgt in zip(source_fields, target_fields):
            source = src.get("value")
            target = tgt.get("value")
            if not isinstance(source, str) or not isinstance(target, str):
                continue
            if source == target or not ZH_RE.search(target):
                continue
            if src.get("key") != tgt.get("key"):
                skipped.append({"file": str(rel), "reason": "field_key_mismatch"})
                continue
            mapped = mapping(rel, tgt)
            if mapped is None or not tgt.get("form_key"):
                skipped.append({"file": str(rel), "reason": f"unsupported_field:{tgt.get('key')}"})
                continue
            source_plugin = str(tgt["form_key"]).split(":", 1)[1].lower()
            if source_plugin in excluded_plugins:
                continue
            dsd_type, editor_id, index = mapped
            if source_plugin in short_plugins:
                local_id = str(tgt["form_key"]).split(":", 1)[0]
                generated_form_id = f"0x{int(local_id, 16):X}|{tgt['plugin']}"
            else:
                generated_form_id = f"{form_id(str(tgt['form_key']), args.master_index, plugin_indices)}|{tgt['plugin']}"
            if f"{generated_form_id}|{dsd_type}" in excluded_entries:
                continue
            item: dict[str, object] = {
                "editor_id": editor_id or "null",
                "form_id": generated_form_id,
                "type": dsd_type,
                "original": source,
                "string": target,
                "status": "TranslationComplete",
            }
            if index is not None:
                item["index"] = index
            entries.append(item)

    unique: list[dict[str, object]] = []
    seen: set[tuple[object, ...]] = set()
    for item in entries:
        key = (item["form_id"], item["type"], item.get("index"), item["original"], item["string"])
        if key not in seen:
            seen.add(key)
            unique.append(item)

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(unique, ensure_ascii=False, indent=4) + "\n", encoding="utf-8")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["form_id", "editor_id", "type", "index", "original", "string"])
        w.writeheader()
        for item in unique:
            w.writerow({k: item.get(k, "") for k in w.fieldnames})
    print(json.dumps({"entries": len(unique), "skipped": len(skipped), "output": str(args.output_json), "report": str(args.report)}, ensure_ascii=False))
    if skipped:
        skip_path = args.report.with_name(args.report.stem + "-skipped.json")
        skip_path.write_text(json.dumps(skipped, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"skipped_report": str(skip_path)}, ensure_ascii=False))
    else:
        skip_path = args.report.with_name(args.report.stem + "-skipped.json")
        if skip_path.exists():
            skip_path.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
