#!/usr/bin/env python3
"""Audit a translated esp against its original for SAFETY, not coverage.

The question this answers: did the translation touch things it must not?
  - EditorID (EDID) changed or containing CJK        -> CRITICAL (breaks refs)
  - VMAD script properties changed                   -> CRITICAL (breaks scripts)
  - non-text subrecords changed                      -> WARN (list them)
  - placeholder / escape sequences lost              -> WARN
  - record set (FormIDs) differs                     -> INFO (coverage overlay ok)
Allowed-to-change subrecords are display-text only.

Usage:
  python tools/audit-translation-safety.py --original A.esp --translated B.esp [--output dir]
Read-only.
"""

from __future__ import annotations

import argparse
import csv
import struct
import sys
import zlib
from pathlib import Path

COMPRESSED = 0x00040000
TEXT_ALLOWED = {"FULL", "NAME", "DESC", "NAM1", "TEXT", "ITXT", "TNAM", "NNAM", "CNAM",
                "ATXT", "SNAM", "XNAM"}
CRITICAL_IF_CHANGED = {"EDID", "VMAD"}
CJK_RE = __import__("re").compile(r"[\u3400-\u9fff]")
PLACEHOLDER_RE = __import__("re").compile(r"%(?:[sdifc]|\d+\$[sdifc])|\\[nrt]|\[[A-Za-z0-9_]+\]")


def _text_like(raw: bytes) -> bool:
    if not raw:
        return False
    printable = sum(1 for b in raw if 32 <= b < 127)
    return printable / len(raw) >= 0.7


def parse(path: Path) -> dict:
    """formid -> (record_type, {subtype: [bytes, ...]})"""
    data = path.read_bytes()
    out = {}

    def walk(s: int, e: int) -> None:
        pos = s
        while pos + 24 <= e:
            rt = data[pos:pos + 4]
            ds = struct.unpack("<I", data[pos + 4:pos + 8])[0]
            if rt == b"GRUP":
                walk(pos + 24, pos + ds)
                pos += ds
                continue
            fl, fid = struct.unpack("<II", data[pos + 8:pos + 16])
            pos += 24
            if pos + ds > e:
                break
            payload = data[pos:pos + ds]
            pos += ds
            if rt == b"TES4":
                continue
            if fl & COMPRESSED:
                try:
                    payload = zlib.decompress(payload)
                except Exception:
                    continue
            subs = {}
            sp = 0
            while sp + 6 <= len(payload):
                st = payload[sp:sp + 4].decode("ascii", "ignore")
                ss = struct.unpack("<H", payload[sp + 4:sp + 6])[0]
                sd = payload[sp + 6:sp + 6 + ss]
                sp += 6 + ss
                subs.setdefault(st, []).append(sd)
            out.setdefault(fid, (rt.decode("ascii", "ignore"), subs))

    walk(0, len(data))
    return out


def audit(orig: Path, trans: Path) -> list[dict]:
    a = parse(orig)
    b = parse(trans)
    issues = []

    for fid, (rtype, subs) in b.items():
        if fid not in a:
            edid = subs.get("EDID", [b""])[0].decode("utf-8", "ignore")
            if CJK_RE.search(edid):
                issues.append({"formid": "%08X" % fid, "record": rtype, "level": "CRITICAL",
                               "kind": "EDID-localized", "detail": edid[:80]})
                continue
            issues.append({"formid": "%08X" % fid, "record": rtype, "level": "INFO",
                           "kind": "record-only-in-translation",
                           "detail": "coverage overlay record (expected for CHS esp)"})
            continue
        a_subs = a[fid][1]
        for st, vals in subs.items():
            a_vals = a_subs.get(st)
            if a_vals == vals:
                continue
            if st in TEXT_ALLOWED:
                if st == "NAME" and not _text_like(vals[0]):
                    issues.append({"formid": "%08X" % fid, "record": rtype, "level": "WARN",
                                   "kind": "NAME-binary-changed", "detail": st})
                continue
            if st in ("DNAM", "RNAM") and _text_like(vals[0]):
                # text-in-disguise fields: MGEF/SPEL description (DNAM),
                # activator prompt (RNAM). Translation of these is legitimate.
                continue
            if st in CRITICAL_IF_CHANGED:
                issues.append({"formid": "%08X" % fid, "record": rtype, "level": "CRITICAL",
                               "kind": f"{st}-changed", "detail": st})
            else:
                issues.append({"formid": "%08X" % fid, "record": rtype, "level": "WARN",
                               "kind": f"{st}-changed", "detail": st})

    # placeholder drift on text fields present in both
    for fid, (rtype, subs) in b.items():
        if fid not in a:
            continue
        for st in ("FULL", "DESC", "NAM1", "TEXT", "ITXT"):
            if st not in subs or st not in a[fid][1]:
                continue
            for ov, nv in zip(a[fid][1][st], subs[st]):
                o, n = ov.decode("utf-8", "ignore"), nv.decode("utf-8", "ignore")
                if PLACEHOLDER_RE.findall(o) != PLACEHOLDER_RE.findall(n):
                    issues.append({"formid": "%08X" % fid, "record": rtype, "level": "WARN",
                                   "kind": "placeholder-drift", "detail": f"{o[:40]} -> {n[:40]}"})
    return issues


def scan_for_bad_localization(mo2: Path, profile: str, out: Path) -> int:
    """Scan every enabled plugin for CRITICAL localization damage:
    CJK inside EditorIDs or VMAD script-property strings (things that must
    never be translated). Needs no original file."""
    import os
    import re
    cjk = re.compile(r"[\u3400-\u9fff]")
    prof = mo2 / "profiles" / profile
    plugins = [ln.strip()
               for ln in (prof / "loadorder.txt").read_text(encoding="utf-8-sig").splitlines()
               if ln.strip() and not ln.startswith("#")]
    mods_dir = mo2 / "mods"
    file_map = {}
    for root, _dirs, files in os.walk(mods_dir):
        for fn in files:
            if fn.lower().endswith((".esp", ".esm", ".esl")):
                rel = Path(root).relative_to(mods_dir).as_posix()
                if rel.startswith(("SKSE/Plugins", "Interface", "MCM", "Sound",
                                   "Meshes", "Textures", "Scripts", "Seq", "Video")):
                    continue
                file_map.setdefault(fn.lower(), Path(root) / fn)
    data_dir = mo2.parent / "Data"
    if data_dir.is_dir():
        for fn in os.listdir(data_dir):
            low = fn.lower()
            if low.endswith((".esp", ".esm", ".esl")) and low not in file_map:
                file_map[low] = data_dir / fn

    rows = []
    for plugin in plugins:
        path = file_map.get(plugin.lower())
        if not path:
            continue
        bad_edid, bad_vmad = [], []
        try:
            raw = path.read_bytes()
        except OSError:
            continue

        def walk(s: int, e: int) -> None:
            pos = s
            while pos + 24 <= e:
                rt = raw[pos:pos + 4]
                ds = struct.unpack("<I", raw[pos + 4:pos + 8])[0]
                if rt == b"GRUP":
                    walk(pos + 24, pos + ds)
                    pos += ds
                    continue
                fl, fid = struct.unpack("<II", raw[pos + 8:pos + 16])
                pos += 24
                if pos + ds > e:
                    break
                payload = raw[pos:pos + ds]
                pos += ds
                if rt == b"TES4":
                    continue
                if fl & COMPRESSED:
                    try:
                        payload = zlib.decompress(payload)
                    except Exception:
                        continue
                sp = 0
                while sp + 6 <= len(payload):
                    st = payload[sp:sp + 4].decode("ascii", "ignore")
                    ss = struct.unpack("<H", payload[sp + 4:sp + 6])[0]
                    sd = payload[sp + 6:sp + 6 + ss]
                    sp += 6 + ss
                    if st == "EDID":
                        t = sd.decode("utf-8", "ignore")
                        if cjk.search(t) and len(bad_edid) < 5:
                            bad_edid.append("%08X %s" % (fid, t[:40]))
                    elif st == "VMAD":
                        for m in re.finditer(rb"[\x20-\x7e\xe4\xb8-\xe9\xbf][\x20-\x7e\xe4\xb8-\xe9\xbf]{2,}", sd):
                            try:
                                t = m.group().decode("utf-8")
                            except Exception:
                                continue
                            if cjk.search(t) and len(bad_vmad) < 5:
                                bad_vmad.append("%08X %s" % (fid, t[:40]))

        walk(0, len(raw))
        if bad_edid or bad_vmad:
            rows.append({"plugin": plugin, "edid_cjk": "; ".join(bad_edid),
                         "vmad_cjk": "; ".join(bad_vmad)})

    if rows:
        with open(out / "bad-localization.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=["plugin", "edid_cjk", "vmad_cjk"])
            w.writeheader()
            w.writerows(rows)
    print(f"bad-localization scan: {len(rows)} plugin(s) with CJK in EDID/VMAD")
    for r in rows[:15]:
        print(f"  {r['plugin']}: EDID[{r['edid_cjk'][:40]}] VMAD[{r['vmad_cjk'][:40]}]")
    return 0


def batch_audit(pkg_dir: Path, mo2: Path, profile: str, out: Path,
                sevenzip=None) -> int:
    """Audit every translation archive in pkg_dir against the installed
    original plugin (same filename) before installing it. Archives whose
    target plugin is already localized are skipped."""
    import os
    import shutil
    import subprocess
    import tempfile

    modlist = [ln[1:].strip()
               for ln in (mo2 / "profiles" / profile / "modlist.txt")
               .read_text(encoding="utf-8-sig").splitlines()
               if ln.startswith("+")]
    # map plugin filename -> path of highest-priority enabled mod copy
    orig_map = {}
    for mod in modlist:
        mdir = mo2 / "mods" / mod
        if not mdir.is_dir():
            continue
        for root, _dirs, files in os.walk(mdir):
            for fn in files:
                if fn.lower().endswith((".esp", ".esm", ".esl")):
                    rel = Path(root).relative_to(mdir).as_posix()
                    if rel.startswith(("SKSE/Plugins", "Interface", "MCM", "Sound",
                                       "Meshes", "Textures", "Scripts", "Seq", "Video")):
                        continue
                    orig_map.setdefault(fn.lower(), Path(root) / fn)

    sevenzip = sevenzip or shutil.which("7z") or shutil.which("7zz")
    if not sevenzip:
        print("batch mode needs 7-Zip: pass --7z <path> or set SEVENZIP env var",
              file=sys.stderr)
        return 1
    rows = []
    archives = sorted(p for p in pkg_dir.iterdir()
                      if p.suffix.lower() in (".zip", ".7z", ".rar"))
    print(f"batch: {len(archives)} archive(s) in {pkg_dir}")
    for arch in archives:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            r = subprocess.run([sevenzip, "e", str(arch), "-o" + str(tmp), "-y"],
                               capture_output=True)
            if r.returncode != 0:
                rows.append({"archive": arch.name, "level": "ERROR", "kind": "archive-broken",
                             "detail": "7z test failed", "formid": "", "record": ""})
                continue
            esp_files = [p for p in tmp.iterdir() if p.suffix.lower() in (".esp", ".esm", ".esl")]
            for esp in esp_files:
                orig = orig_map.get(esp.name.lower())
                if orig is None:
                    rows.append({"archive": arch.name, "level": "INFO", "kind": "no-original-found",
                                 "detail": esp.name, "formid": "", "record": ""})
                    continue
                if _already_localized(orig):
                    rows.append({"archive": arch.name, "level": "SKIP", "kind": "already-installed",
                                 "detail": esp.name, "formid": "", "record": ""})
                    continue
                issues = audit(orig, esp)
                crit = [i for i in issues if i["level"] == "CRITICAL"]
                warn = [i for i in issues if i["level"] == "WARN"]
                level = "PASS" if not crit else "FAIL"
                for i in (crit + warn)[:8]:
                    rows.append({"archive": arch.name, "level": i["level"],
                                 "kind": i["kind"], "detail": f"{esp.name} {i['formid']} {i['detail'][:60]}",
                                 "formid": i["formid"], "record": i["record"]})
                if not (crit or warn):
                    rows.append({"archive": arch.name, "level": "PASS", "kind": "clean",
                                 "detail": esp.name, "formid": "", "record": ""})
                print(f"  {level:4s} {arch.name[:60]} -> {esp.name} "
                      f"({len(crit)} critical, {len(warn)} warn)")

    with open(out / "batch-safety.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["archive", "level", "kind", "detail", "formid", "record"])
        w.writeheader()
        w.writerows(rows)
    return 0


def _already_localized(path: Path) -> bool:
    _, cjks = _quick_cjk(path)
    return cjks > 10


def _quick_cjk(path: Path) -> tuple[int, int]:
    import re
    cjk = re.compile(r"[\u3400-\u9fff]")
    raw = path.read_bytes()
    fields = cjks = 0

    def walk(s, e):
        nonlocal fields, cjks
        pos = s
        while pos + 24 <= e:
            rt = raw[pos:pos + 4]
            ds = struct.unpack("<I", raw[pos + 4:pos + 8])[0]
            if rt == b"GRUP":
                walk(pos + 24, pos + ds)
                pos += ds
                continue
            fl, _ = struct.unpack("<II", raw[pos + 8:pos + 16])
            pos += 24
            if pos + ds > e:
                break
            payload = raw[pos:pos + ds]
            pos += ds
            if rt == b"TES4" or not (fl & COMPRESSED):
                if not (fl & COMPRESSED):
                    pass
            if fl & COMPRESSED:
                try:
                    payload = zlib.decompress(payload)
                except Exception:
                    continue
            sp = 0
            while sp + 6 <= len(payload):
                st = payload[sp:sp + 4].decode("ascii", "ignore")
                ss = struct.unpack("<H", payload[sp + 4:sp + 6])[0]
                sd = payload[sp + 6:sp + 6 + ss]
                sp += 6 + ss
                if st in ("FULL", "DESC", "NAM1", "TEXT", "ITXT"):
                    t = sd.decode("utf-8", "ignore")
                    fields += 1
                    cjks += len(cjk.findall(t))

    walk(0, len(raw))
    return fields, cjks


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--original", type=Path, help="original esp (for diff audit)")
    ap.add_argument("--translated", type=Path, help="translated esp (for diff audit)")
    ap.add_argument("--mo2", type=Path, help="MO2 instance dir (for --scan / --batch-dir)")
    ap.add_argument("--profile", default="Default")
    ap.add_argument("--batch-dir", type=Path, help="dir of translation archives to batch-audit")
    ap.add_argument("--7z", dest="sevenzip",
                    help="7-Zip executable (default: SEVENZIP env var or PATH)")
    ap.add_argument("--output", type=Path, help="report dir (default: ./translation-audit)")
    args = ap.parse_args()
    out = args.output or (Path.cwd() / "translation-audit")
    out.mkdir(parents=True, exist_ok=True)

    if args.mo2 and args.batch_dir:
        return batch_audit(args.batch_dir, args.mo2, args.profile, out, args.sevenzip)
    if args.mo2:
        return scan_for_bad_localization(args.mo2, args.profile, out)
    if not (args.original and args.translated):
        ap.error("need --original+--translated (diff) or --mo2 (scan)")
    issues = audit(args.original, args.translated)
    with open(out / "safety-issues.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["formid", "record", "level", "kind", "detail"])
        w.writeheader()
        w.writerows(issues)

    from collections import Counter
    levels = Counter(i["level"] for i in issues)
    kinds = Counter(i["kind"] for i in issues)
    print(f"audit: {args.translated.name} vs {args.original.name}")
    print(f"  issues: {dict(levels)}")
    print(f"  kinds : {dict(kinds)}")
    critical = [i for i in issues if i["level"] == "CRITICAL"]
    for i in critical[:20]:
        print(f"  CRITICAL {i['kind']} {i['formid']} {i['record']}: {i['detail'][:60]}")
    warns = [i for i in issues if i["level"] == "WARN"]
    for i in warns[:20]:
        print(f"  WARN     {i['kind']} {i['formid']} {i['record']}: {i['detail'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
