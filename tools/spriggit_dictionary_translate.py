#!/usr/bin/env python3
"""Apply approved local dictionaries to Spriggit YAML without touching plugins.

The input tree must be a Spriggit serialization.  The output tree is a copied
serialization with only exact, validated string replacements applied.  Binary
plugins are produced later by Spriggit deserialize into a separate staging mod.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import shutil
from pathlib import Path


ZH_RE = re.compile(r"[\u3400-\u9fff]")
VALUE_RE = re.compile(r"^(?P<indent>\s*)Value:\s*(?P<rest>.*?)(?:\r?\n)?$")
TARGET_RE = re.compile(r"^(?P<indent>\s*)TargetLanguage:\s*English\s*$")


def decode_scalar(text: str) -> str | None:
    text = text.strip()
    if not text or text in {">-", ">", "|", "|-", "|+", ">+"}:
        return None
    if text.startswith('"') and text.endswith('"'):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text.startswith(("0x", "[", "{", "!")):
        return None
    if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
        return None
    return text


def yaml_quote(value: str) -> str:
    # JSON double-quoted strings are valid YAML scalars and preserve tags,
    # apostrophes, backslashes, and newlines without hand-rolled escaping.
    return json.dumps(value, ensure_ascii=False)


def folded_block(lines: list[str], value_indent: int) -> str:
    parts: list[str] = []
    for line in lines:
        if not line.strip():
            parts.append("")
            continue
        content = line[value_indent + 2 :] if len(line) > value_indent + 2 else ""
        parts.append(content.rstrip())
    return " ".join(parts).strip()


def placeholders(value: str) -> list[str]:
    # Conservative token check.  These are common Skyrim formatting/alias
    # markers; a mismatch is held for review rather than auto-applied.
    return sorted(
        re.findall(r"<[^>]+>|\$[A-Za-z0-9_]+|%[A-Za-z0-9_]+%|\\n|\[[^\]]+\]", value)
    )


def load_eet_dictionary(path: Path) -> dict[str, str]:
    """Extract exact English->Chinese field pairs from an xTranslator EET file.

    EET stores localized fields as: four-byte field tag, four-byte UTF-8 byte
    length, source bytes, four-byte UTF-8 byte length, translated bytes.  We
    only accept pairs whose target contains CJK, and never write the EET file.
    """
    data = path.read_bytes()
    result: dict[str, str] = {}
    for i in range(0, max(0, len(data) - 12), 4):
        tag = data[i : i + 4]
        if not re.fullmatch(rb"[A-Z0-9]{4}", tag):
            continue
        try:
            source_len = struct.unpack_from("<I", data, i + 4)[0]
            source_start = i + 8
            source_end = source_start + source_len
            if not (0 < source_len < 200_000 and source_end + 4 <= len(data)):
                continue
            target_len = struct.unpack_from("<I", data, source_end)[0]
            target_start = source_end + 4
            target_end = target_start + target_len
            if not (0 < target_len < 200_000 and target_end <= len(data)):
                continue
            source = data[source_start:source_end].decode("utf-8")
            target = data[target_start:target_end].decode("utf-8")
        except (UnicodeDecodeError, struct.error):
            continue
        if source.strip() and ZH_RE.search(target):
            result.setdefault(source, target)
    return result


def load_dictionaries(
    json_paths: list[Path], eet_paths: list[Path]
) -> tuple[dict[str, str], list[dict[str, str]]]:
    merged: dict[str, str] = {}
    conflicts: list[dict[str, str]] = []
    source_for: dict[str, str] = {}
    sources: list[tuple[Path, dict[str, str]]] = []
    for path in eet_paths:
        sources.append((path, load_eet_dictionary(path)))
    for path in json_paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Dictionary is not an object: {path}")
        sources.append((path, data))
    for path, data in sources:
        for source, target in data.items():
            if not isinstance(source, str) or not isinstance(target, str):
                continue
            if source in merged and merged[source] != target:
                conflicts.append(
                    {
                        "source": source,
                        "winner": merged[source],
                        "winner_dictionary": source_for[source],
                        "candidate": target,
                        "candidate_dictionary": str(path),
                    }
                )
                continue
            merged[source] = target
            source_for[source] = str(path)
    return merged, conflicts


def process_yaml(path: Path, output_root: Path, dictionary: dict[str, str], report: list[dict[str, str]]) -> None:
    rel = path.relative_to(path.parents[0])
    # Caller passes the actual root separately by changing cwd below.
    del rel


def translate_tree(input_root: Path, output_root: Path, dictionary: dict[str, str], report: list[dict[str, str]]) -> None:
    if output_root.exists():
        shutil.rmtree(output_root)
    shutil.copytree(input_root, output_root)

    for path in sorted(output_root.rglob("*.yaml")):
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        out: list[str] = []
        english_target_indent: int | None = None
        i = 0
        while i < len(lines):
            line = lines[i]
            target_match = TARGET_RE.match(line.rstrip("\r\n"))
            if target_match:
                english_target_indent = len(target_match.group("indent"))
                out.append(line)
                i += 1
                continue

            value_match = VALUE_RE.match(line.rstrip("\r\n"))
            if value_match and english_target_indent is not None:
                value_indent = len(value_match.group("indent"))
                rest = value_match.group("rest")
                if value_indent < english_target_indent:
                    english_target_indent = None
                    out.append(line)
                    i += 1
                    continue

                source = decode_scalar(rest)
                consumed = 1
                if source is None and rest.strip() in {">-", ">", "|", "|-", "|+", ">+"}:
                    block: list[str] = []
                    j = i + 1
                    while j < len(lines):
                        candidate = lines[j].rstrip("\r\n")
                        if candidate.strip() and len(candidate) <= value_indent:
                            break
                        if not candidate.strip() and j + 1 < len(lines):
                            block.append(candidate)
                            j += 1
                            continue
                        block.append(candidate)
                        j += 1
                    source = folded_block(block, value_indent)
                    consumed = j - i

                if source is not None:
                    target = dictionary.get(source)
                    status = "unmatched"
                    if ZH_RE.search(source):
                        status = "already_chinese"
                    elif target is not None and target != source and ZH_RE.search(target):
                        if placeholders(source) == placeholders(target):
                            status = "translated"
                            newline = "\n" if line.endswith("\n") else ""
                            out.append(f"{value_match.group('indent')}Value: {yaml_quote(target)}{newline}")
                        else:
                            status = "placeholder_mismatch"
                    elif target is not None:
                        status = "non_chinese_candidate"

                    report.append(
                        {
                            "file": str(path),
                            "source": source,
                            "target": target or "",
                            "status": status,
                        }
                    )
                    if status == "translated":
                        i += consumed
                        english_target_indent = None
                        continue

                english_target_indent = None
                out.append(line)
                i += 1
                continue

            # A new sibling field ends the TargetLanguage/Value pair.
            if english_target_indent is not None and line.strip() and len(line) <= english_target_indent:
                english_target_indent = None
            out.append(line)
            i += 1

        path.write_text("".join(out), encoding="utf-8", newline="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--dictionary", required=True, action="append", type=Path)
    parser.add_argument(
        "--eet-dictionary",
        action="append",
        default=[],
        type=Path,
        help="Mod-specific xTranslator .eet dictionary; these take precedence over JSON dictionaries.",
    )
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--conflicts", required=True, type=Path)
    args = parser.parse_args()

    dictionaries, conflicts = load_dictionaries(args.dictionary, args.eet_dictionary)
    report: list[dict[str, str]] = []
    translate_tree(args.input_root, args.output_root, dictionaries, report)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["file", "source", "target", "status"])
        writer.writeheader()
        writer.writerows(report)
    args.conflicts.parent.mkdir(parents=True, exist_ok=True)
    with args.conflicts.open("w", encoding="utf-8") as fh:
        json.dump(conflicts, fh, ensure_ascii=False, indent=2)

    counts: dict[str, int] = {}
    for row in report:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(json.dumps({"values": len(report), "counts": counts, "conflicts": len(conflicts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
