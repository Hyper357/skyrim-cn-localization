#!/usr/bin/env python3
"""Scan an MO2 load order for localization status. Read-only.

Detects, for every enabled plugin, whether Chinese text is reachable in
game, across four layers:

  1. the plugin's own text records (CJK inside the esp/esm/esl)
  2. Interface/Strings files for localized plugins (the WithLight method)
  3. Dynamic String Distributor JSON coverage under SKSE/Plugins/
  4. non-plugin text files (MCM configs, Interface/Translations, PrismaUI)

Modes (composable):

  scan          default: full scan -> scan.csv + untranslated.csv
  --previous F  incremental diff vs an earlier scan.csv (newly untranslated)
  --verify      lingua language-confidence spot check of the verdicts
  --downloads   cross-reference mo2/downloads for CHS packages vs state

Read-only: never edits plugins, modlist.txt, or installed mod files.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import struct
import sys
import zlib
from collections import Counter
from datetime import datetime
from pathlib import Path

CJK_RE = re.compile(r"[\u3400-\u9fff]")
TEXT_SUBRECORDS = ("FULL", "NAME", "DESC", "NAM1", "TEXT", "ITXT", "TNAM", "NNAM", "CNAM")
PATH_SUFFIXES = (".nif", ".dds", ".xwm", ".fuz", ".wav", ".mp3", ".ogg", ".bto", ".btr",
                 ".tri", ".egm", ".pex", ".json", ".bik", ".lip")
COMPRESSED = 0x00040000
LOCALIZED_FLAG = 0x80  # TES4 header flags: 0x01 Master, 0x80 Localized
TEXT_FILE_SUFFIXES = (".json", ".html", ".htm", ".js", ".txt", ".ini", ".cfg", ".xml")
CJK_EVIDENCE_PREFIXES = ("mcm/config/", "interface/translations/", "prismaui/",
                         "strings/", "skse/plugins/", "interface/")
DLG_TYPES = ("DIAL", "INFO", "QUST", "MESG", "BOOK")
TRANS_MARKERS = re.compile(
    r"(\bCHS\b|\bCHT\b|\bSC\b|Chinese|Simplified|Mandarin|Traditional|"
    r"汉化|中文|翻译|国语|简体|繁體|With ?Light|\bWL\b|\bLITE\b|v\d+|"
    r"\d+(\.\d+)*|[-\s]+$)", re.I)


def is_path_like(s: str) -> bool:
    s = s.strip()
    if not s:
        return False
    low = s.lower()
    return low.endswith(PATH_SUFFIXES) or "/" in s or "\\" in s


def is_text_like(raw: bytes) -> bool:
    if not raw:
        return False
    printable = sum(1 for b in raw if 32 <= b < 127)
    return printable / len(raw) >= 0.7


def cjk_count(s: str) -> int:
    return len(CJK_RE.findall(s))


def ascii_printable_count(s: str) -> int:
    return sum(1 for ch in s if 32 <= ord(ch) < 127)


def _cjk_ratio(stat: dict) -> float:
    total = stat["cjk"] + stat["ascii"]
    return stat["cjk"] / total if total else 0.0


def parse_plugin(path: Path) -> dict:
    """Text stats for one plugin file. Recurses into GRUPs (24-byte TES5 header)."""
    with open(path, "rb") as fh:
        data = fh.read()
    stat = {"text_fields": 0, "cjk": 0, "ascii": 0, "localized": False,
            "dlg_weight": 0}

    def walk(start: int, end: int) -> None:
        pos = start
        while pos + 24 <= end:
            rtype = data[pos:pos + 4]
            dsize = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            if rtype == b"GRUP":
                walk(pos + 24, pos + dsize)
                pos += dsize
                continue
            flags, _fid = struct.unpack("<II", data[pos + 8:pos + 16])
            pos += 24
            if pos + dsize > end:
                break
            payload = data[pos:pos + dsize]
            pos += dsize
            if rtype == b"TES4":
                stat["localized"] = bool(flags & LOCALIZED_FLAG)
                continue
            if flags & COMPRESSED:
                try:
                    payload = zlib.decompress(payload)
                except Exception:
                    continue
            rk = rtype.decode("ascii", "ignore")
            if rk in DLG_TYPES:
                stat["dlg_weight"] += 1
            sp = 0
            plen = len(payload)
            while sp + 6 <= plen:
                stype = payload[sp:sp + 4]
                ssize = struct.unpack("<H", payload[sp + 4:sp + 6])[0]
                sdata = payload[sp + 6:sp + 6 + ssize]
                sp += 6 + ssize
                key = stype.decode("ascii", "ignore")
                if key not in TEXT_SUBRECORDS:
                    continue
                if key in ("NAME", "TNAM", "NNAM") and not is_text_like(sdata):
                    continue
                text = sdata.decode("utf-8", "ignore")
                if not text.strip():
                    continue
                if key == "NAME" and is_path_like(text):
                    continue
                a = ascii_printable_count(text)
                c = cjk_count(text)
                if a + c == 0:
                    continue
                stat["text_fields"] += 1
                stat["cjk"] += c
                stat["ascii"] += a

    walk(0, len(data))
    return stat


def read_strings_cjk(path: Path) -> int:
    try:
        text = path.read_bytes().decode("utf-8", "ignore")
    except OSError:
        return 0
    return cjk_count(text)


def index_mods(mods: Path, enabled_mods: list[str]) -> dict:
    """Build per-plugin file index with mod ownership, plus strings/DSD/evidence maps."""
    plugin_index, strings_index, dsd_index, dsd_dir_index = {}, {}, {}, {}
    mod_cjk_files = {}

    for mod in enabled_mods:
        mdir = mods / mod
        if not mdir.is_dir():
            continue
        for root, _dirs, files in os.walk(mdir):
            rootp = Path(root)
            for fn in files:
                low = fn.lower()
                rel = rootp.relative_to(mdir).as_posix()
                if low.endswith((".esp", ".esm", ".esl")):
                    if rel.startswith(("SKSE/Plugins", "Interface/Strings", "Strings", "MCM",
                                       "Sound", "Meshes", "Textures", "Scripts", "Seq", "Video")):
                        continue
                    plugin_index.setdefault(low, (mod, rootp / fn))
                elif low.endswith(".strings") and ("_english" in low or "_chinese" in low):
                    base = fn.rsplit("_", 1)[0].lower()
                    strings_index.setdefault(base, []).append((mod, rootp / fn))
                elif rootp.name.lower() == "dynamicstringdistributor" and low.endswith(".json"):
                    base = fn.lower()[: -len(".json")]
                    dsd_index.setdefault(base, []).append((mod, rootp / fn))
                elif low.endswith(TEXT_FILE_SUFFIXES) and rel.lower().startswith(CJK_EVIDENCE_PREFIXES):
                    try:
                        with open(rootp / fn, "rb") as fh:
                            head = fh.read(262144)
                        if CJK_RE.search(head.decode("utf-8", "ignore")):
                            lst = mod_cjk_files.setdefault(mod, [])
                            if len(lst) < 3:
                                lst.append(rel)
                    except OSError:
                        pass

    # DSD subdirectory form: DynamicStringDistributor/<plugin>/<any>.json
    for root, dirs, _files in os.walk(mods):
        rp = Path(root)
        if rp.name.lower() != "dynamicstringdistributor":
            continue
        for d in dirs:
            if not d.lower().endswith((".esp", ".esm", ".esl")):
                continue
            ddir = rp / d
            owner = next((m for m in enabled_mods
                          if _rel_to(ddir, mods / m) is not None), None)
            if owner:
                jsons = [f for f in os.listdir(ddir) if f.lower().endswith(".json")]
                if jsons:
                    dsd_dir_index.setdefault(d.lower(), []).append((owner, ddir, jsons))
    return {"plugin": plugin_index, "strings": strings_index,
            "dsd": dsd_index, "dsd_dir": dsd_dir_index,
            "evidence": mod_cjk_files}


def _rel_to(child: Path, parent: Path) -> Path | None:
    try:
        return child.relative_to(parent)
    except ValueError:
        return None


def scan(mo2: Path, profile: str, threshold: int, ratio: float = 0.50) -> tuple[list[dict], dict]:
    profile_dir = mo2 / "profiles" / profile
    modlist = [ln[1:].strip()
               for ln in (profile_dir / "modlist.txt").read_text(encoding="utf-8-sig").splitlines()
               if ln.startswith("+")]
    plugins = [ln.strip()
               for ln in (profile_dir / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines()
               if ln.strip() and not ln.startswith("#")]
    mods = mo2 / "mods"
    idx = index_mods(mods, modlist)

    # stock Data plugins (vanilla + CC): not owned by any mod
    data_dir = mo2.parent / "Data"
    if data_dir.is_dir():
        for fn in os.listdir(data_dir):
            low = fn.lower()
            if low.endswith((".esp", ".esm", ".esl")) and low not in idx["plugin"]:
                idx["plugin"].setdefault(low, ("<stock Data>", data_dir / fn))

    rows = []
    for plugin in plugins:
        low = plugin.lower()
        entry = idx["plugin"].get(low)
        mod_name, fpath = ("<not found>", None) if entry is None else entry
        stat = parse_plugin(fpath) if fpath and fpath.is_file() else None

        base = plugin.rsplit(".", 1)[0].lower()
        strings_cjk = strings_winner = 0
        if stat and stat["localized"]:
            for cand in idx["strings"].get(base, []):
                strings_cjk = read_strings_cjk(cand[1])
                strings_winner = cand[1].name
                break
            if not strings_cjk:
                for fn in ("%s_english.STRINGS" % plugin, "%s_chinese.STRINGS" % plugin):
                    p = mo2.parent / "Data" / "Interface" / "Strings" / fn
                    if p.is_file():
                        strings_cjk = read_strings_cjk(p)
                        strings_winner = p.name
                        break

        dsd_entries = dsd_winner = 0
        for cand in idx["dsd"].get(plugin.lower(), []):
            try:
                jdata = json.loads(cand[1].read_text(encoding="utf-8-sig"))
                n = len(jdata) if isinstance(jdata, list) else 1
                if n:
                    dsd_entries += n
                    dsd_winner = dsd_winner or cand[0]
            except Exception:
                pass
        for cand in idx["dsd_dir"].get(plugin.lower(), []):
            owner, ddir, jsons = cand
            for jn in jsons:
                try:
                    jdata = json.loads((ddir / jn).read_text(encoding="utf-8-sig"))
                    n = len(jdata) if isinstance(jdata, list) else 1
                    if n:
                        dsd_entries += n
                        dsd_winner = dsd_winner or owner
                except Exception:
                    pass

        if stat is None:
            status, note = "not-found", "plugin file not found in any enabled mod or Data"
        elif stat["text_fields"] == 0:
            status, note = "no-text", "no translatable text fields found"
        elif stat["localized"] and strings_cjk > 0:
            status, note = "strings-ok", f"strings CJK={strings_cjk} ({strings_winner})"
        elif stat["cjk"] > threshold and _cjk_ratio(stat) >= ratio:
            status, note = "localized-ok", f"esp CJK={stat['cjk']} ({_cjk_ratio(stat):.0%})"
        elif dsd_entries > 0:
            status, note = "dsd-only", f"dsd entries={dsd_entries} from {dsd_winner}"
        elif stat["cjk"] > 0:
            status, note = "partial", (f"esp CJK={stat['cjk']} but only {_cjk_ratio(stat):.0%} "
                                       "of text is Chinese")
        else:
            status, note = "untranslated", "no CJK source found"
        if status == "untranslated" and idx["evidence"].get(mod_name):
            note += " (CJK files: " + ", ".join(idx["evidence"][mod_name]) + ")"

        rows.append({
            "plugin": plugin, "mod": mod_name, "status": status, "note": note,
            "text_fields": stat["text_fields"] if stat else 0,
            "ascii_chars": stat["ascii"] if stat else 0,
            "cjk_esp": stat["cjk"] if stat else 0,
            "localized": stat["localized"] if stat else False,
            "strings_cjk": strings_cjk,
            "dsd_entries": dsd_entries,
            "dlg_weight": stat["dlg_weight"] if stat else 0,
        })
    summary = Counter(r["status"] for r in rows)
    return rows, dict(summary)


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def incremental(rows: list[dict], previous: Path, out: Path) -> None:
    old = {r["plugin"].lower(): r for r in
           csv.DictReader(open(previous, encoding="utf-8-sig"))}
    new = {r["plugin"].lower(): r for r in rows}
    added = [r for k, r in new.items() if k not in old]
    newly_untranslated = [r for r in added if r["status"] == "untranslated"]
    now_localized = [r for k, r in new.items()
                     if k in old and old[k]["status"] == "untranslated"
                     and r["status"] in ("localized-ok", "strings-ok", "dsd-only")]
    status_changed = [r for k, r in new.items()
                      if k in old and old[k]["status"] != r["status"]]
    newly_untranslated.sort(key=lambda r: (-int(r["dlg_weight"]), -int(r["text_fields"])))
    for name, lst in (("added", added), ("newly-untranslated", newly_untranslated),
                      ("now-localized", now_localized), ("status-changed", status_changed)):
        if lst:
            write_csv(out / f"incremental-{name}.csv", lst)
    print(f"incremental: +{len(added)} new plugins, "
          f"{len(newly_untranslated)} newly untranslated, "
          f"{len(now_localized)} now localized, "
          f"{len(status_changed)} status changes")
    for r in newly_untranslated[:40]:
        print(f"  NEW UNTRANSLATED dlg={r['dlg_weight']:5d} f={r['text_fields']:5d} "
              f"{r['plugin']}  [{r['mod'][:48]}]")


def verify(rows: list[dict], out: Path, samples: int, mo2: Path) -> None:
    try:
        from lingua import LanguageDetectorBuilder, Language
    except ImportError:
        print("--verify needs lingua:  pip install lingua-language-detector", file=sys.stderr)
        return
    det = LanguageDetectorBuilder.from_languages(Language.ENGLISH, Language.CHINESE).build()
    mods_dir = mo2 / "mods"
    # rebuild plugin file map for the plugins we will sample
    file_map = {}
    for root, _dirs, files in os.walk(mods_dir):
        for fn in files:
            if fn.lower().endswith((".esp", ".esm", ".esl")):
                rel = Path(root).relative_to(mods_dir).as_posix()
                if rel.startswith(("SKSE/Plugins", "Interface", "MCM", "Sound",
                                   "Meshes", "Textures", "Scripts", "Seq", "Video")):
                    continue
                file_map.setdefault(fn.lower(), Path(root) / fn)
    picks = ([r for r in rows if r["status"] == "untranslated"][:samples]
             + [r for r in rows if r["status"] == "localized-ok"][:samples])
    results = []
    for r in picks:
        entry = file_map.get(r["plugin"].lower())
        if entry is None:
            continue
        texts = _text_samples(entry, 60)
        if not texts:
            continue
        lang = det.detect_language_of(" ".join(texts))
        ok = (r["status"] == "untranslated" and lang == Language.ENGLISH) or \
             (r["status"] == "localized-ok" and lang == Language.CHINESE)
        results.append({
            "plugin": r["plugin"], "status": r["status"],
            "detected": str(lang).split(".")[-1], "match": ok,
            "samples": min(len(texts), 3),
        })
    if results:
        write_csv(out / "verify.csv", results)
    good = sum(1 for x in results if x["match"])
    print(f"verify: {good}/{len(results)} verdicts confirmed by lingua "
          f"({[x['detected'] for x in results[:8]]})")


def _text_samples(path: Path, limit: int) -> list[str]:
    out = []
    with open(path, "rb") as fh:
        data = fh.read()

    def walk(s, e):
        pos = s
        while pos + 24 <= e:
            rt = data[pos:pos + 4]
            ds = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            if rt == b"GRUP":
                walk(pos + 24, pos + ds)
                pos += ds
                continue
            fl, _ = struct.unpack("<II", data[pos + 8:pos + 16])
            pos += 24
            payload = data[pos:pos + ds]
            pos += ds
            if fl & COMPRESSED:
                try:
                    payload = zlib.decompress(payload)
                except Exception:
                    continue
            sp = 0
            while sp + 6 <= len(payload) and len(out) < limit:
                st = payload[sp:sp + 4].decode("ascii", "ignore")
                ss = struct.unpack("<H", payload[sp + 4:sp + 6])[0]
                sd = payload[sp + 6:sp + 6 + ss]
                sp += 6 + ss
                if st not in ("FULL", "DESC", "NAM1", "TEXT"):
                    continue
                t = sd.decode("utf-8", "ignore").strip()
                if 10 <= len(t) <= 200 and not is_path_like(t):
                    out.append(t)

    walk(0, len(data))
    return out


def check_downloads(mo2: Path, rows: list[dict], out: Path) -> None:
    downloads = mo2 / "downloads"
    mods_dir = mo2 / "mods"
    meta_files = list(downloads.glob("*.meta"))
    pkgs = []
    for meta in meta_files:
        try:
            txt = meta.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.search(r"^modID=(\d+)$", txt, re.M)
        n = re.search(r'^name=(.*)$', txt, re.M)
        if m:
            pkgs.append({"modid": int(m.group(1)), "name": n.group(1) if n else meta.name})
    chs = [p for p in pkgs if TRANS_MARKERS.search(p["name"])]
    # match CHS package -> enabled mod by English-name word overlap
    untranslated_mods = {r["mod"] for r in rows if r["status"] == "untranslated"}
    results = []
    for p in chs:
        best = None
        best_score = 0.0
        for mod in untranslated_mods:
            score = _name_overlap(p["name"], mod)
            if score > best_score:
                best, best_score = mod, score
        if best and best_score >= 0.4:
            results.append({"chinese_package": p["name"], "modid": p["modid"],
                            "matches_mod": best, "overlap": round(best_score, 2)})
    if results:
        write_csv(out / "downloaded-not-installed.csv", results)
    print(f"downloads: {len(chs)} CHS packages in library, "
          f"{len(results)} match an untranslated mod")
    for r in results:
        print(f"  DL-BUT-NOT-INSTALLED modid={r['modid']} {r['chinese_package'][:55]} -> {r['matches_mod'][:40]}")


def _name_overlap(a: str, b: str) -> float:
    def words(s: str) -> set[str]:
        s = TRANS_MARKERS.sub(" ", s)
        return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", s) if w.lower() not in
                {"the", "and", "for", "with", "version", "edition", "se", "ae", "sse"}}
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / max(len(wa), len(wb))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mo2", type=Path, required=True, help="MO2 instance dir (contains ModOrganizer.ini)")
    ap.add_argument("--profile", default="Default")
    ap.add_argument("--output", type=Path, help="report dir (default: ./localization-scan)")
    ap.add_argument("--threshold", type=int, default=10, help="CJK chars to consider localized")
    ap.add_argument("--ratio", type=float, default=0.50,
                    help="min CJK share of total text for localized-ok (default 0.50)")
    ap.add_argument("--previous", type=Path, help="earlier scan.csv for incremental diff")
    ap.add_argument("--verify", type=int, nargs="?", const=20, metavar="N",
                    help="lingua spot-check N untranslated + N localized plugins")
    ap.add_argument("--downloads", action="store_true",
                    help="cross-reference mo2/downloads CHS packages vs state")
    args = ap.parse_args()

    out = args.output or (Path.cwd() / "localization-scan")
    out.mkdir(parents=True, exist_ok=True)
    rows, summary = scan(args.mo2, args.profile, args.threshold, args.ratio)
    write_csv(out / "scan.csv", rows)
    untranslated = [r for r in rows if r["status"] == "untranslated"]
    untranslated.sort(key=lambda r: (-int(r["dlg_weight"]), -int(r["text_fields"])))
    write_csv(out / "untranslated.csv", untranslated)
    with open(out / "summary.json", "w", encoding="utf-8") as fh:
        json.dump({"scanned": len(rows), "summary": summary,
                   "generated": datetime.now().isoformat(timespec="seconds")}, fh,
                  ensure_ascii=False, indent=1)
    print(f"scan: {len(rows)} plugins -> {summary}")
    print(f"untranslated with text: {len(untranslated)}")

    if args.previous:
        incremental(rows, args.previous, out)
    if args.verify is not None:
        verify(rows, out, args.verify, args.mo2)
    if args.downloads:
        check_downloads(args.mo2, rows, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
