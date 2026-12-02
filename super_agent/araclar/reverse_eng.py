"""Tersine mühendislik ve SQL statik analiz araçları — kanıta dayalı çıktı."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from pathlib import Path

from ..guvenlik import yol_guvenli
from ..registry import arac


def _which(name: str) -> str | None:
    return shutil.which(name)


def _run(cmd: list[str], timeout: int = 60) -> dict:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return {
            "komut": " ".join(cmd),
            "kod": r.returncode,
            "stdout": (r.stdout or "")[-8000:],
            "stderr": (r.stderr or "")[-2000:],
            "basarili": r.returncode == 0,
        }
    except FileNotFoundError:
        return {"komut": " ".join(cmd), "kod": -1, "stdout": "", "stderr": "komut yok", "basarili": False}
    except subprocess.TimeoutExpired:
        return {"komut": " ".join(cmd), "kod": -1, "stdout": "", "stderr": "zaman aşımı", "basarili": False}


def _hash_file(yol: Path) -> dict:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return {"sha256": h.hexdigest(), "boyut": yol.stat().st_size}


def _magic_guess(data: bytes) -> str:
    if data[:4] == b"\x7fELF":
        return "ELF"
    if data[:2] == b"MZ":
        return "PE/MZ"
    if data[:4] == b"\xca\xfe\xba\xbe" or data[:4] == b"\xcf\xfa\xed\xfe":
        return "Mach-O"
    if data[:2] == b"PK":
        return "ZIP/JAR/APK"
    if data[:4] == b"\x00asm":
        return "WebAssembly"
    if data[:4] == b"\x7fELF":
        return "ELF"
    return "unknown"


@arac("Binary/artefakt keşif: hash, format, strings, readelf/objdump özeti (kanıtlı).",
      grup="re",
      anahtar=("binary", "reverse", "elf", "strings", "readelf", "objdump", "hash", "keşif"),
      parametreler={"hedef": "Dosya yolu", "strings_min": "Min string uzunluğu", "disasm": "true ise objdump -d özeti"})
def re_kesif_ve_parmak_izi(hedef: str, strings_min: int = 6, disasm: bool = False) -> str:
    try:
        yol = yol_guvenli(hedef)
    except PermissionError as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    if not yol.is_file():
        return json.dumps({"hata": f"dosya yok: {yol}"}, ensure_ascii=False)

    meta = _hash_file(yol)
    data = yol.read_bytes()[:4096]
    meta["format_guess"] = _magic_guess(data)
    meta["dosya"] = str(yol)

    kanitlar = []
    eksik = []

    # file komutu
    if _which("file"):
        r = _run(["file", "-b", str(yol)])
        kanitlar.append(r)
        meta["file"] = r.get("stdout", "").strip()
    else:
        eksik.append("file (apt: file)")
        meta["file"] = f"python-magic yok; magic={meta['format_guess']}"

    # strings
    if _which("strings"):
        r = _run(["strings", "-n", str(int(strings_min)), str(yol)], timeout=30)
        kanitlar.append({"komut": r["komut"], "kod": r["kod"]})
        lines = [ln for ln in (r.get("stdout") or "").splitlines() if ln.strip()]
        meta["strings_ornek"] = lines[:40]
        meta["strings_adet"] = len(lines)
    else:
        eksik.append("strings (binutils)")
        # fallback
        text = re.findall(rb"[\x20-\x7e]{" + str(int(strings_min)).encode() + rb",}", yol.read_bytes()[:2_000_000])
        meta["strings_ornek"] = [t.decode("ascii", "ignore") for t in text[:40]]
        meta["strings_adet"] = len(text)

    if meta["format_guess"] == "ELF" or (meta.get("file") or "").upper().find("ELF") >= 0:
        if _which("readelf"):
            r = _run(["readelf", "-h", str(yol)])
            kanitlar.append(r)
            meta["readelf_header"] = (r.get("stdout") or "")[:2000]
            r2 = _run(["readelf", "-d", str(yol)])
            kanitlar.append({"komut": r2["komut"], "kod": r2["kod"]})
            meta["dynamic"] = (r2.get("stdout") or "")[:2000]
            r3 = _run(["readelf", "-s", str(yol)])
            syms = re.findall(r"\s+(\w+)\s*$", r3.get("stdout") or "", re.M)
            meta["sembol_ornek"] = syms[:40]
        else:
            eksik.append("readelf")
        if _which("nm"):
            r = _run(["nm", "-D", str(yol)])
            kanitlar.append({"komut": r["komut"], "kod": r["kod"]})
            meta["nm_dynamic"] = (r.get("stdout") or "")[:1500]
        if disasm and _which("objdump"):
            r = _run(["objdump", "-d", str(yol)], timeout=90)
            kanitlar.append({"komut": r["komut"], "kod": r["kod"]})
            meta["disasm_ozet"] = (r.get("stdout") or "")[:4000]
        elif disasm:
            eksik.append("objdump")

    if meta["format_guess"].startswith("ZIP") and _which("unzip"):
        r = _run(["unzip", "-l", str(yol)])
        kanitlar.append(r)
        meta["zip_liste"] = (r.get("stdout") or "")[:2500]

    # Gelişmiş RE araçları durumu
    for ad, paket in (
        ("radare2", "radare2"), ("rizin", "rizin"), ("ghidra", "ghidra"),
        ("binwalk", "binwalk"), ("strace", "strace"), ("ltrace", "ltrace"),
        ("frida", "frida-tools"), ("apktool", "apktool"), ("jadx", "jadx"),
    ):
        if not _which(ad) and not _which(ad.replace("radare2", "r2")):
            eksik.append(f"{ad} ({paket})")

    return json.dumps({
        "basarili": True,
        "meta": meta,
        "kanit_komutlari": [{"komut": k.get("komut"), "kod": k.get("kod")} for k in kanitlar],
        "eksik_araclar": sorted(set(eksik)),
        "not": "Varsayım değil; çıktılar yukarıdaki komut kanıtlarına dayanır.",
    }, ensure_ascii=False)


@arac("ELF/binary üzerinde objdump/nm/readelf ile sembol ve disassembly analizi.",
      grup="re",
      anahtar=("disasm", "objdump", "sembol", "fonksiyon", "reverse"),
      parametreler={"hedef": "Binary yolu", "sembol": "Opsiyonel fonksiyon adı", "max_satir": "Disasm satır sınırı"})
def re_sembol_ve_disasm(hedef: str, sembol: str = "", max_satir: int = 80) -> str:
    try:
        yol = yol_guvenli(hedef)
    except PermissionError as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    if not yol.is_file():
        return json.dumps({"hata": f"yok: {yol}"}, ensure_ascii=False)
    if not _which("objdump"):
        return json.dumps({"hata": "objdump yok", "kurulum": "binutils"}, ensure_ascii=False)
    if sembol:
        r = _run(["objdump", "-d", "--disassemble=" + sembol, str(yol)], timeout=90)
    else:
        r = _run(["objdump", "-d", str(yol)], timeout=90)
    lines = (r.get("stdout") or "").splitlines()
    return json.dumps({
        "basarili": r["basarili"],
        "komut": r["komut"],
        "disasm": "\n".join(lines[: int(max_satir)]),
        "satir_toplam": len(lines),
        "stderr": r.get("stderr", "")[:500],
    }, ensure_ascii=False)


@arac("Dinamik iz: strace/ltrace/gdb batch (kuruluysa); yoksa net eksik raporu.",
      grup="re",
      anahtar=("strace", "ltrace", "gdb", "dinamik", "syscall"),
      parametreler={"hedef": "Çalıştırılabilir", "argumanlar": "Argümanlar", "mod": "strace|ltrace|gdb", "sure": "timeout sn"})
def re_dinamik_iz(hedef: str, argumanlar: str = "", mod: str = "strace", sure: int = 8) -> str:
    try:
        yol = yol_guvenli(hedef)
    except PermissionError as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    mod = (mod or "strace").lower()
    args = argumanlar.split() if argumanlar else []
    sure = max(1, min(int(sure or 8), 30))

    if mod == "strace":
        if not _which("strace"):
            return json.dumps({"hata": "strace yok", "kurulum": "apt install strace"}, ensure_ascii=False)
        r = _run(["timeout", str(sure), "strace", "-f", "-o", "/dev/stdout", str(yol), *args], timeout=sure + 5)
    elif mod == "ltrace":
        if not _which("ltrace"):
            return json.dumps({"hata": "ltrace yok", "kurulum": "apt install ltrace"}, ensure_ascii=False)
        r = _run(["timeout", str(sure), "ltrace", "-f", "-o", "/dev/stdout", str(yol), *args], timeout=sure + 5)
    elif mod == "gdb":
        if not _which("gdb"):
            return json.dumps({"hata": "gdb yok"}, ensure_ascii=False)
        r = _run(["gdb", "-batch", "-ex", "run", "-ex", "bt", "-ex", "quit", "--args", str(yol), *args], timeout=sure + 10)
    else:
        return json.dumps({"hata": f"mod desteklenmiyor: {mod}"}, ensure_ascii=False)

    parsed = _parse_syscalls(r.get("stdout", "") + r.get("stderr", ""))
    return json.dumps({
        "basarili": r["basarili"],
        "komut": r["komut"],
        "cikti_ornek": (r.get("stdout") or r.get("stderr") or "")[-4000:],
        "syscall_ozet": parsed,
    }, ensure_ascii=False)


def _parse_syscalls(text: str) -> dict:
    counts: dict[str, int] = {}
    for m in re.finditer(r"\b([a-z0-9_]+)\(", text):
        name = m.group(1)
        if name in ("if", "for", "while", "switch"):
            continue
        counts[name] = counts.get(name, 0) + 1
    top = sorted(counts.items(), key=lambda x: -x[1])[:25]
    return {"top": top, "benzersiz": len(counts)}


@arac("SQL statik analiz: injection riski, WHERE eksikleri, SELECT *; sqlite ile çalıştırma testi.",
      grup="analiz",
      anahtar=("sql", "sqlite", "injection", "sorgu", "schema"),
      parametreler={
          "sql": "SQL metni",
          "calistir": "true ise geçici SQLite DB'de dene",
          "sema": "Opsiyonel CREATE TABLE ifadeleri",
      })
def sql_analiz_ve_test(sql: str, calistir: bool = True, sema: str = "") -> str:
    sql = sql or ""
    bulgular = []

    # Statik kurallar
    if re.search(r"\bSELECT\s+\*\b", sql, re.I):
        bulgular.append({
            "tur": "stil/performans",
            "siddet": "dusuk",
            "mesaj": "SELECT * kullanımı; açık kolon listesi tercih edin.",
            "kanit": "regex SELECT *",
        })
    if re.search(r"(\"\s*\+|'\s*\+|f[\"'].*\{|format\s*\(.*SELECT|%\s*\(.*SELECT)", sql, re.I | re.S):
        bulgular.append({
            "tur": "guvenlik",
            "siddet": "yuksek",
            "mesaj": "Olası string birleştirme ile SQL; parametreli sorgu (placeholders) kullanın.",
            "kanit": "string concat / format deseni",
        })
    if re.search(r"\b(DELETE|UPDATE)\b", sql, re.I) and not re.search(r"\bWHERE\b", sql, re.I):
        bulgular.append({
            "tur": "mantik",
            "siddet": "yuksek",
            "mesaj": "WHERE olmadan DELETE/UPDATE tüm tabloyu etkiler.",
            "kanit": "DELETE/UPDATE + WHERE yok",
        })
    if re.search(r"\bGROUP\s+BY\b", sql, re.I):
        # kaba: SELECT listesinde agg olmayan kolon uyarısı basit kontrol
        if re.search(r"SELECT\s+.+\bFROM\b", sql, re.I | re.S) and not re.search(r"\b(COUNT|SUM|AVG|MIN|MAX)\s*\(", sql, re.I):
            bulgular.append({
                "tur": "sql",
                "siddet": "orta",
                "mesaj": "GROUP BY var; seçilen kolonların grup veya agregat olduğundan emin olun.",
                "kanit": "GROUP BY + agregat yok gibi",
            })

    sonuc_calisma = None
    if calistir:
        try:
            con = sqlite3.connect(":memory:")
            cur = con.cursor()
            if sema.strip():
                for stmt in filter(None, re.split(r";\s*", sema)):
                    cur.execute(stmt)
            # yalnızca tek statement güvenli dene
            cur.execute(sql)
            if sql.strip().lower().startswith("select"):
                rows = cur.fetchmany(20)
                cols = [d[0] for d in cur.description] if cur.description else []
                sonuc_calisma = {"ok": True, "kolonlar": cols, "satirlar": rows}
            else:
                con.commit()
                sonuc_calisma = {"ok": True, "rowcount": cur.rowcount}
            con.close()
        except Exception as e:
            sonuc_calisma = {"ok": False, "hata": str(e)}
            bulgular.append({
                "tur": "calisma",
                "siddet": "yuksek",
                "mesaj": f"SQLite çalıştırma hatası: {e}",
                "kanit": "sqlite3 in-memory execute",
            })

    return json.dumps({
        "basarili": True,
        "bulgular": bulgular,
        "calistirma": sonuc_calisma,
        "motor": "python sqlite3 stdlib",
        "cli_sqlite3": bool(_which("sqlite3")),
    }, ensure_ascii=False)


@arac("Kurulu RE/analiz araç envanteri ve eksik paket önerileri.",
      grup="re",
      anahtar=("re", "envanter", "which", "araç", "arac"),
      parametreler={})
def re_arac_envanter() -> str:
    adlar = {
        "file": "file", "strings": "binutils", "nm": "binutils", "objdump": "binutils",
        "readelf": "binutils", "xxd": "vim-common", "hexdump": "bsdmainutils",
        "radare2": "radare2", "rizin": "rizin", "ghidra": "ghidra", "gdb": "gdb",
        "lldb": "lldb", "strace": "strace", "ltrace": "ltrace", "frida": "frida-tools",
        "binwalk": "binwalk", "unzip": "unzip", "apktool": "apktool", "jadx": "jadx",
        "sha256sum": "coreutils", "sqlite3": "sqlite3",
    }
    kurulu, eksik = {}, []
    for a, pkg in adlar.items():
        p = _which(a)
        if p:
            kurulu[a] = p
        else:
            eksik.append({"arac": a, "paket": pkg})
    return json.dumps({"kurulu": kurulu, "eksik": eksik}, ensure_ascii=False)
