"""Debugger, ADB, vision ve ses araçları."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..registry import arac
from .. import config, hardware
from ..llm import kurulu_modeller

try:
    import urllib.request
except Exception:
    urllib = None


def _run(cmd: list[str] | str, cwd: str | None = None, timeout: int = 120, env: dict | None = None) -> dict:
    if isinstance(cmd, str):
        shell = True
        args = cmd
    else:
        shell = False
        args = cmd
    e = os.environ.copy()
    if env:
        e.update(env)
    try:
        r = subprocess.run(
            args, cwd=cwd, shell=shell, capture_output=True, text=True,
            timeout=timeout, env=e,
        )
        out = (r.stdout or "") + (r.stderr or "")
        return {"kod": r.returncode, "cikti": out[-12000:], "basarili": r.returncode == 0}
    except subprocess.TimeoutExpired:
        return {"kod": -1, "cikti": "zaman aşımı", "basarili": False}
    except Exception as e:
        return {"kod": -1, "cikti": str(e), "basarili": False}


def _run_sandboxed(cmd: list[str], cwd: str, timeout: int = 120, env: dict | None = None) -> dict:
    try:
        from ..sandbox import apply_resource_limits, sandbox_command

        workdir = Path(cwd).resolve()
        sandboxed, clean_env = sandbox_command(cmd, workdir)
        separator = sandboxed.index("--")
        for key, value in (env or {}).items():
            if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", key):
                raise ValueError(f"Invalid sandbox environment variable name: {key}")
            sandboxed[separator:separator] = ["--setenv", key, str(value)]
            clean_env[key] = str(value)
            separator += 3
        result = subprocess.run(
            sandboxed,
            cwd=str(workdir),
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=timeout,
            preexec_fn=apply_resource_limits,
        )
        output = (result.stdout or "") + (result.stderr or "")
        return {"kod": result.returncode, "cikti": output[-12000:], "basarili": result.returncode == 0}
    except subprocess.TimeoutExpired:
        return {"kod": -1, "cikti": "zaman aşımı", "basarili": False}
    except Exception as exc:
        return {"kod": -1, "cikti": f"Sandboxed execution failed: {exc}", "basarili": False}


def _parse_debug_output(cikti: str) -> dict:
    hatalar = []
    for m in re.finditer(r"(?P<dosya>[\w./\\-]+\.\w+):(?P<satir>\d+)(?::(?P<kol>\d+))?:?\s*(?P<mesaj>.+)", cikti):
        hatalar.append({
            "dosya": m.group("dosya"), "satir": int(m.group("satir")),
            "fonksiyon": None, "hata_mesaji": m.group("mesaj").strip()[:300],
        })
    for m in re.finditer(r'File "([^"]+)", line (\d+), in (\w+)', cikti):
        hatalar.append({
            "dosya": m.group(1), "satir": int(m.group(2)),
            "fonksiyon": m.group(3), "hata_mesaji": "traceback",
        })
    stack = []
    for line in cikti.splitlines():
        if re.search(r"\b(at |#\d+|File \"|panic:|FATAL|backtrace|Traceback)", line, re.I):
            stack.append(line.strip()[:240])
    oneri = None
    if "cannot find value" in cikti or "NameError" in cikti:
        oneri = "Tanımsız değişken/isim; tanımlama veya import kontrol et."
    elif "borrow" in cikti or "move" in cikti:
        oneri = "Rust ownership/borrow hatası; clone veya referans kullanımını gözden geçir."
    elif "NullPointer" in cikti or "nil pointer" in cikti:
        oneri = "Boş referans; null kontrolü ekle."
    return {
        "hatalar": hatalar[:30],
        "stack_trace": stack[:40],
        "onerilen_duzeltme": oneri,
        "ozet": "; ".join(
            f"{h.get('dosya')}:{h.get('satir')} {h.get('hata_mesaji','')[:50]}" for h in hatalar[:5]
        ),
    }


@arac("Çok dilli debugger/analiz çalıştırır (pdb, gdb, lldb, dlv, node, flutter...).",
      grup="debug",
      anahtar=("debug", "debugger", "backtrace", "pdb", "gdb", "dlv", "lldb"),
      parametreler={
          "dil": "python|rust|go|c|cpp|node|flutter|dart|java|dotnet|shell|auto",
          "hedef": "Betik, binary veya proje yolu",
          "argumanlar": "Program argümanları",
          "komutlar": "Debugger batch komutları (bt, info locals)",
      })
def debugger_calistir(dil: str = "auto", hedef: str = ".", argumanlar: str = "", komutlar: str = "bt") -> str:
    from ..guvenlik import yol_guvenli

    try:
        hedef_p = yol_guvenli(hedef)
        workspace = Path(os.getenv("SUPER_AGENT_WORKSPACE", str(config.PROJECT_ROOT))).expanduser().resolve()
        hedef_p.relative_to(workspace)
    except (PermissionError, ValueError) as exc:
        return json.dumps({"hata": f"Debugger target must be inside the workspace: {exc}"}, ensure_ascii=False)
    run_cwd = str(hedef_p if hedef_p.is_dir() else hedef_p.parent)
    dil = (dil or "auto").lower()
    if dil == "auto":
        suf = hedef_p.suffix.lower()
        dil = {
            ".py": "python", ".rs": "rust", ".go": "go", ".c": "c", ".cpp": "cpp",
            ".js": "node", ".ts": "node", ".dart": "dart",
        }.get(suf, "python")

    cikti_birikim = []
    if dil == "python":
        py = shutil.which("python3") or shutil.which("python")
        if not py:
            return json.dumps({"hata": "python yok"}, ensure_ascii=False)
        if hedef_p.is_file() and hedef_p.suffix == ".py":
            r = _run_sandboxed(
                [py, "-m", "trace", "--trace", str(hedef_p)] + (argumanlar.split() if argumanlar else []),
                cwd=run_cwd,
                timeout=60,
            )
            # daha kullanışlı: derleme + çalıştırma hatası
            r2 = _run_sandboxed(
                [py, str(hedef_p)] + (argumanlar.split() if argumanlar else []),
                cwd=run_cwd,
                timeout=60,
            )
            cikti_birikim.append(r2.get("cikti", ""))
            parsed = _parse_debug_output(r2.get("cikti", ""))
            return json.dumps({"dil": "python", "basarili": r2["basarili"], "cikti": r2["cikti"][-4000:], **parsed}, ensure_ascii=False)
        r = _run_sandboxed([py, "-m", "pytest", str(hedef_p), "--tb=short", "-q"], cwd=run_cwd, timeout=120)
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": "python", "basarili": r["basarili"], "cikti": r["cikti"][-4000:], **parsed}, ensure_ascii=False)

    if dil == "rust":
        env = {"RUST_BACKTRACE": "1"}
        r = _run_sandboxed(["cargo", "test", "--", "--nocapture"], cwd=run_cwd, timeout=180, env=env)
        gdb = shutil.which("rust-gdb") or shutil.which("gdb")
        extra = ""
        if gdb and hedef_p.is_file() and os.access(hedef_p, os.X_OK):
            r2 = _run_sandboxed(
                [gdb, "-batch", "-ex", "run", "-ex", "bt", "-ex", "quit", str(hedef_p)],
                cwd=run_cwd,
                timeout=60,
            )
            extra = r2.get("cikti", "")
        parsed = _parse_debug_output(r.get("cikti", "") + "\n" + extra)
        return json.dumps({"dil": "rust", "basarili": r["basarili"], "cikti": (r["cikti"] + extra)[-5000:], **parsed}, ensure_ascii=False)

    if dil == "go":
        dlv = shutil.which("dlv")
        if dlv:
            r = _run_sandboxed([dlv, "test", "--", "-test.v"], cwd=run_cwd, timeout=120)
        else:
            r = _run_sandboxed(["go", "test", "-race", "./..."], cwd=run_cwd, timeout=120)
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": "go", "basarili": r["basarili"], "cikti": r["cikti"][-5000:], **parsed}, ensure_ascii=False)

    if dil in ("c", "cpp"):
        gdb = shutil.which("gdb") or shutil.which("lldb")
        if not gdb:
            return json.dumps({"hata": "gdb/lldb yok"}, ensure_ascii=False)
        if "lldb" in gdb:
            r = _run_sandboxed([gdb, "-b", "-o", "run", "-o", "bt", "-o", "quit", str(hedef_p)], cwd=run_cwd, timeout=60)
        else:
            r = _run_sandboxed(
                [gdb, "-batch", "-ex", "run", "-ex", "bt", "-ex", "info locals", "-ex", "quit", str(hedef_p)],
                cwd=run_cwd,
                timeout=60,
            )
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": dil, "basarili": r["basarili"], "cikti": r["cikti"][-5000:], **parsed}, ensure_ascii=False)

    if dil == "node":
        node = shutil.which("node")
        if not node:
            return json.dumps({"hata": "node yok"}, ensure_ascii=False)
        r = _run_sandboxed(
            [node, "--trace-warnings", str(hedef_p)] + (argumanlar.split() if argumanlar else []),
            cwd=run_cwd,
            timeout=60,
        )
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": "node", "basarili": r["basarili"], "cikti": r["cikti"][-4000:], **parsed}, ensure_ascii=False)

    if dil in ("flutter", "dart"):
        if shutil.which("flutter") and dil == "flutter":
            r = _run_sandboxed(["flutter", "test"], cwd=run_cwd, timeout=180)
        elif shutil.which("dart"):
            r = _run_sandboxed(["dart", "test"], cwd=run_cwd, timeout=120)
        else:
            return json.dumps({"hata": "flutter/dart yok"}, ensure_ascii=False)
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": dil, "basarili": r["basarili"], "cikti": r["cikti"][-5000:], **parsed}, ensure_ascii=False)

    if dil == "shell":
        r = _run_sandboxed(["bash", "-x", str(hedef_p)], cwd=run_cwd, timeout=60)
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": "shell", "basarili": r["basarili"], "cikti": r["cikti"][-4000:], **parsed}, ensure_ascii=False)

    if dil == "dotnet" and shutil.which("dotnet"):
        r = _run_sandboxed(
            ["dotnet", "test", "--logger", "console;verbosity=detailed"],
            cwd=run_cwd,
            timeout=180,
        )
        parsed = _parse_debug_output(r.get("cikti", ""))
        return json.dumps({"dil": "dotnet", "basarili": r["basarili"], "cikti": r["cikti"][-5000:], **parsed}, ensure_ascii=False)

    return json.dumps({"hata": f"desteklenmeyen veya araçsız dil: {dil}"}, ensure_ascii=False)


# -------------------- ADB --------------------

def _adb() -> str | None:
    return shutil.which("adb")


def _fastboot() -> str | None:
    return shutil.which("fastboot")


def _adb_devices(adb: str) -> list[dict[str, str]]:
    result = _run([adb, "devices", "-l"], timeout=15)
    devices = []
    for line in (result.get("cikti") or "").splitlines()[1:]:
        fields = line.strip().split()
        if len(fields) >= 2 and fields[1] in ("device", "unauthorized", "offline"):
            devices.append({"serial": fields[0], "state": fields[1], "details": " ".join(fields[2:])})
    return devices


def _adb_target(adb: str, device_id: str = "") -> tuple[list[str] | None, dict | None]:
    devices = _adb_devices(adb)
    if device_id:
        selected = next((device for device in devices if device["serial"] == device_id), None)
        if not selected:
            return None, {"hata": "İstenen ADB cihazı bağlı değil.", "cihazlar": devices}
        if selected["state"] != "device":
            return None, {"hata": f"ADB cihazı kullanılamıyor: {selected['state']}", "cihaz": selected}
        return [adb, "-s", device_id], None
    ready = [device for device in devices if device["state"] == "device"]
    if len(ready) == 1:
        return [adb, "-s", ready[0]["serial"]], None
    if len(ready) > 1:
        return None, {"hata": "Birden fazla cihaz bağlı; cihaz_id ile hedefi açıkça seç.", "cihazlar": ready}
    return None, {"hata": "Yetkili/bağlı ADB cihazı bulunamadı.", "cihazlar": devices}


def _android_output_path(path: str) -> Path:
    workspace = Path(config.WORKSPACE).expanduser().resolve()
    target = Path(path).expanduser()
    target = target if target.is_absolute() else workspace / target
    resolved = target.resolve()
    if resolved != workspace and workspace not in resolved.parents:
        raise ValueError(f"Android çıktısı yalnızca çalışma alanına kaydedilebilir: {workspace}")
    return resolved


def _confirm_android_change(device_id: str, description: str) -> bool:
    if not sys.stdin.isatty():
        return False
    from .. import cli_ui
    return cli_ui.ask_choice(
        "Android cihazında değişiklik için onay",
        ["Devam et (bir kez)", "Reddet"],
        default=2,
        details=f"Cihaz: {device_id}\nİşlem: {description}",
        aliases={"e": 1, "evet": 1, "y": 1, "yes": 1, "h": 2, "hayır": 2, "hayir": 2, "n": 2},
    ) == 1


def _redact_android_output(text: str) -> str:
    value = re.sub(
        r"(?i)\b(authorization|password|passwd|token|secret|api[_ -]?key)\b"
        r"(\s*[:=]\s*)(?:Bearer\s+)?[^\s,;]+",
        r"\1\2[REDACTED]",
        text,
    )
    value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", value)
    value = re.sub(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", "[REDACTED_EMAIL]", value, flags=re.I)
    value = re.sub(
        r"(?i)\b(phone|mobile|telephone|msisdn)\b(\s*[:=]\s*)[+()\d.\-\s]{7,24}",
        r"\1\2[REDACTED_PHONE]",
        value,
    )
    value = re.sub(r"(?<!\w)\+\d[\d().\-\s]{6,}\d(?!\w)", "[REDACTED_PHONE]", value)
    value = re.sub(
        r"(?im)\b(ssid|bssid|mac(?: address)?)\b(\s*[:=]\s*)[^\s,;]+",
        r"\1\2[REDACTED]",
        value,
    )
    return value


@arac("Bağlı Android cihazları ve ekran/API bilgisi listeler.",
      grup="adb", anahtar=("adb", "cihaz", "android", "devices"),
      parametreler={"cihaz_id": "Birden fazla cihaz varsa açıkça seçilecek seri"})
def adb_cihazlar_ve_bilgi(cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb kurulu değil", "oneri": "android-tools-adb veya platform-tools kur"}, ensure_ascii=False)
    devices = _adb_devices(adb)
    if not cihaz_id and len([device for device in devices if device["state"] == "device"]) != 1:
        return json.dumps({"cihazlar": devices, "uyari": "Tek cihaz seçilemiyorsa cihaz_id ile açıkça hedef seç."}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    info = {"cihaz_id": base[2], "android_version": None, "api": None, "wm_size": None, "wm_density": None}
    for prop, args in (
        ("android_version", base + ["shell", "getprop", "ro.build.version.release"]),
        ("api", base + ["shell", "getprop", "ro.build.version.sdk"]),
        ("wm_size", base + ["shell", "wm", "size"]),
        ("wm_density", base + ["shell", "wm", "density"]),
    ):
        rr = _run(args, timeout=15)
        info[prop] = (rr.get("cikti") or "").strip()
    return json.dumps(info, ensure_ascii=False)


@arac("Fastboot sürümünü ve bağlı bootloader cihazlarını listeler; cihaza yazmaz.",
      grup="adb", anahtar=("fastboot", "bootloader", "android", "cihaz"),
      parametreler={})
def fastboot_cihazlari_listele() -> str:
    fastboot = _fastboot()
    if not fastboot:
        return json.dumps({"hata": "fastboot kurulu değil", "oneri": "Android platform-tools kur"}, ensure_ascii=False)
    version = _run([fastboot, "--version"], timeout=10)
    devices = _run([fastboot, "devices", "-l"], timeout=15)
    return json.dumps({
        "basarili": version["basarili"] and devices["basarili"],
        "version": version.get("cikti", "")[:300],
        "cihazlar": [line.strip() for line in devices.get("cikti", "").splitlines() if line.strip()],
        "guvenlik": "Yalnızca envanter sorgusu; flash, erase, unlock ve reboot işlemleri çalıştırılmaz.",
    }, ensure_ascii=False)


@arac("Android cihazdan sınırlı, salt-okunur tanılama bilgisi alır.",
      grup="adb", anahtar=("adb", "android", "tanı", "tani", "battery", "paket", "depolama", "wifi", "bellek"),
      parametreler={
          "kategori": "system|battery|storage|packages|wifi|memory",
          "cihaz_id": "Birden fazla cihaz varsa açıkça seçilecek seri",
      })
def adb_tanilama(kategori: str, cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb kurulu değil"}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    commands = {
        "system": ["shell", "getprop", "ro.build.version.release"],
        "battery": ["shell", "dumpsys", "battery"],
        "storage": ["shell", "df", "-h", "/data"],
        "packages": ["shell", "pm", "list", "packages", "-3"],
        "wifi": ["shell", "cmd", "wifi", "status"],
        "memory": ["shell", "dumpsys", "meminfo", "-summary"],
    }
    key = (kategori or "").lower()
    if key not in commands:
        return json.dumps({"hata": "kategori system|battery|storage|packages|wifi|memory olmalı"}, ensure_ascii=False)
    result = _run(base + commands[key], timeout=30)
    return json.dumps({
        "basarili": result["basarili"],
        "cihaz_id": base[2],
        "kategori": key,
        "cikti": _redact_android_output(result.get("cikti", ""))[:6000],
    }, ensure_ascii=False)


@arac("adb logcat ile çökme/ANR/Flutter hatalarını özetler.",
      grup="adb", anahtar=("logcat", "crash", "anr", "androidruntime"),
      parametreler={"satir": "Son kaç satır (varsayılan 200)", "cihaz_id": "Hedef cihaz seri"})
def adb_logcat_ve_crash(satir: int = 200, cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb yok"}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    r = _run(base + ["logcat", "-d", "-t", str(max(1, min(int(satir or 200), 1000)))], timeout=30)
    cikti = _redact_android_output(r.get("cikti") or "")
    satırlar = [ln for ln in cikti.splitlines() if re.search(
        r"FATAL EXCEPTION|AndroidRuntime|ANR in|Flutter|Dart|SIGSEGV|Fatal signal|Exception", ln, re.I
    )]
    return json.dumps({
        "basarili": r["basarili"],
        "filtre_adet": len(satırlar),
        "crash_satirlari": satırlar[-80:],
        "ozet": "\n".join(satırlar[-15:]),
    }, ensure_ascii=False)


@arac("ADB ile cihaz ekran görüntüsü alır (PNG).",
      grup="adb", anahtar=("screencap", "ekran", "screenshot", "adb"),
      parametreler={"dosya_yolu": "Çalışma alanı içindeki PNG yolu", "cihaz_id": "Hedef cihaz seri"})
def adb_ekran_goruntusu(dosya_yolu: str = "adb_screen.png", cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb yok"}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    try:
        yol = _android_output_path(dosya_yolu)
        r = subprocess.run(base + ["exec-out", "screencap", "-p"], capture_output=True, timeout=30)
        if r.returncode != 0 or not r.stdout:
            return json.dumps({"hata": "screencap başarısız", "stderr": (r.stderr or b"")[:300].decode("utf-8", "ignore")}, ensure_ascii=False)
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_bytes(r.stdout)
        return json.dumps({"basarili": True, "dosya": str(yol), "boyut": len(r.stdout)}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"hata": str(e)}, ensure_ascii=False)


@arac("ADB UI etkileşimi: tap, swipe, text, keyevent, am start, uiautomator dump.",
      grup="adb", anahtar=("tap", "swipe", "ui", "adb", "dokun"),
      parametreler={
          "islem": "dump|tap|swipe|text|keyevent|start (değişikliklerde terminal onayı gerekir)",
          "cihaz_id": "Hedef cihaz seri",
          "x": "tap/swipe x", "y": "tap/swipe y",
          "x2": "swipe x2", "y2": "swipe y2", "ms": "swipe süre ms",
          "metin": "input text", "tus": "keyevent kodu",
          "aktivite": "am start bileşeni", "cikti_xml": "dump xml yolu",
      })
def adb_ui_etkilesim(islem: str = "dump", x: int = 0, y: int = 0, x2: int = 0, y2: int = 0,
                     ms: int = 300, metin: str = "", tus: int = 0, aktivite: str = "",
                     cikti_xml: str = "ui_dump.xml", cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb yok"}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    cihaz_id = base[2]
    islem = (islem or "tap").lower()
    if islem not in ("tap", "swipe", "text", "keyevent", "start", "dump"):
        return json.dumps({"hata": f"bilinmeyen islem: {islem}"}, ensure_ascii=False)
    if islem != "dump":
        details = {
            "tap": f"ekranda ({x},{y}) noktasına dokun",
            "swipe": f"ekranda ({x},{y}) noktasından ({x2},{y2}) noktasına kaydır",
            "text": "cihaz ekranına metin gönder",
            "keyevent": f"Android keyevent {tus} gönder",
            "start": f"{aktivite} Android aktivitesini başlat",
        }[islem]
        if not _confirm_android_change(cihaz_id, details):
            return json.dumps({"hata": "İşlem iptal edildi veya interaktif terminal onayı yok.", "onay_gerekli": True}, ensure_ascii=False)
    if islem == "tap":
        r = _run(base + ["shell", "input", "tap", str(x), str(y)])
    elif islem == "swipe":
        r = _run(base + ["shell", "input", "swipe", str(x), str(y), str(x2), str(y2), str(ms)])
    elif islem == "text":
        safe = re.sub(r"[^\w\s@.+\-]", "", metin or "").replace(" ", "%s")
        r = _run(base + ["shell", "input", "text", safe])
    elif islem == "keyevent":
        r = _run(base + ["shell", "input", "keyevent", str(tus)])
    elif islem == "start":
        r = _run(base + ["shell", "am", "start", "-n", aktivite])
    elif islem == "dump":
        remote = "/sdcard/uidump.xml"
        _run(base + ["shell", "uiautomator", "dump", remote], timeout=30)
        local = _android_output_path(cikti_xml)
        local.parent.mkdir(parents=True, exist_ok=True)
        r = _run(base + ["pull", remote, str(local)], timeout=30)
        bounds = []
        if local.exists():
            txt = local.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'text="([^"]*)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', txt):
                bounds.append({
                    "text": _redact_android_output(m.group(1)),
                    "bounds": [int(m.group(i)) for i in range(2, 6)],
                })
            return json.dumps({"basarili": True, "xml": str(local), "ogeler": bounds[:80]}, ensure_ascii=False)
    else:
        return json.dumps({"hata": f"bilinmeyen islem: {islem}"}, ensure_ascii=False)
    return json.dumps({"basarili": r["basarili"], "cikti": r.get("cikti", "")[:500]}, ensure_ascii=False)


@arac("İnteraktif terminal onayıyla APK yükler, uygulamayı başlatır ve logcat ile çökme kontrol eder.",
      grup="adb", anahtar=("apk", "install", "yukle", "android"),
      parametreler={"apk_yolu": "APK dosyası", "paket": "Paket adı (başlatma)", "aktivite": "opsiyonel aktivite", "cihaz_id": "Hedef cihaz seri"})
def adb_apk_yukle_ve_test(apk_yolu: str, paket: str = "", aktivite: str = "", cihaz_id: str = "") -> str:
    adb = _adb()
    if not adb:
        return json.dumps({"hata": "adb yok"}, ensure_ascii=False)
    base, error = _adb_target(adb, cihaz_id)
    if error:
        return json.dumps(error, ensure_ascii=False)
    apk = Path(apk_yolu).expanduser()
    if not apk.is_file():
        return json.dumps({"hata": f"APK yok: {apk}"}, ensure_ascii=False)
    if not _confirm_android_change(base[2], f"APK yükle: {apk.name}" + (f" ve {paket} paketini başlat" if paket else "")):
        return json.dumps({"hata": "İşlem iptal edildi veya interaktif terminal onayı yok.", "onay_gerekli": True}, ensure_ascii=False)
    r = _run(base + ["install", "-r", str(apk)], timeout=120)
    if not r["basarili"] and "Success" not in r.get("cikti", ""):
        return json.dumps({"basarili": False, "asama": "install", "cikti": r["cikti"][-2000:]}, ensure_ascii=False)
    if paket and aktivite:
        _run(base + ["shell", "am", "start", "-n", f"{paket}/{aktivite}"])
    elif paket:
        _run(base + ["shell", "monkey", "-p", paket, "-c", "android.intent.category.LAUNCHER", "1"])
    time.sleep(2)
    logs = _run(base + ["logcat", "-d", "-t", "100"], timeout=20)
    crash = [ln for ln in _redact_android_output(logs.get("cikti") or "").splitlines()
             if re.search(r"FATAL|AndroidRuntime|ANR|Flutter", ln, re.I)]
    return json.dumps({
        "basarili": len(crash) == 0,
        "install": r.get("cikti", "")[-500:],
        "crash_satirlari": crash[-20:],
    }, ensure_ascii=False)


# -------------------- Vision --------------------

def _vision_model_sec() -> str:
    override = getattr(config, "VISION_MODEL", "") or os.getenv("SUPER_AGENT_VISION_MODEL", "")
    oncelik = [
        "gemma4:12b-it-qat", "gemma4:12b", "gemma4-claude:latest",
        "llava", "llava:latest", "bakllava", "minicpm-v",
    ]
    installed = kurulu_modeller(yenile=True)
    if installed is None:
        raise RuntimeError("Ollama model envanteri okunamadı; vision modeli güvenle seçilemiyor.")

    if override:
        candidates = [override] if override in installed else sorted(
            name for name in installed if ":" not in override and name.split(":")[0] == override
        )
        if not candidates:
            raise ValueError(f"Yapılandırılan vision modeli kurulu değil: {override}")
    else:
        candidates = []
        for preferred in oncelik:
            matches = sorted(
                name for name in installed
                if name == preferred or name.split(":")[0] == preferred.split(":")[0]
            )
            candidates.extend(name for name in matches if name not in candidates)
        candidates.extend(
            name for name in sorted(installed)
            if any(token in name.lower() for token in ("llava", "vision", "minicpm-v", "bakllava", "gemma4"))
            and name not in candidates
        )

    device = hardware.snapshot(refresh=True)
    force_large = os.getenv("SUPER_AGENT_ESKALASYON") == "1"
    for model in candidates:
        size = hardware.model_size_gb(model)
        if size and hardware.model_can_load(
            model, size, force_large=force_large, hardware=device
        )[0]:
            return model
    raise RuntimeError("Kurulu vision modellerinden hiçbiri mevcut RAM/VRAM bütçesine sığmıyor.")


def _resim_b64(yol_veya_url: str) -> tuple[str | None, str | None]:
    s = yol_veya_url.strip()
    try:
        if s.startswith("http://") or s.startswith("https://"):
            from ..safe_http import get as safe_http_get
            response = safe_http_get(
                s,
                headers={"User-Agent": "SuperAgent/2.8"},
                timeout=30,
                max_bytes=12_000_000,
            )
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                return None, "Yalnızca kamuya açık image/* URL'leri kabul edilir."
            data = response.content
            return base64.b64encode(data).decode("ascii"), None
        from ..guvenlik import yol_guvenli
        p = yol_guvenli(s, yazma=False)
        if not p.is_file():
            return None, f"dosya yok: {p}"
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}:
            return None, "Yalnızca yaygın resim dosyaları analiz edilebilir."
        if p.stat().st_size > 12_000_000:
            return None, "Resim 12 MB sınırını aşıyor."
        return base64.b64encode(p.read_bytes()).decode("ascii"), None
    except Exception as e:
        return None, str(e)


@arac("Resim/ekran görüntüsünü vision model ile analiz eder (OCR, UI konumları).",
      grup="vision", anahtar=("resim", "görsel", "gorsel", "ocr", "analiz", "ekran"),
      parametreler={"kaynak": "Dosya yolu veya URL", "soru": "Analiz sorusu"})
def resim_analiz_et(kaynak: str, soru: str = "") -> str:
    b64, err = _resim_b64(kaynak)
    if err:
        return json.dumps({"hata": err}, ensure_ascii=False)
    try:
        model = _vision_model_sec()
    except (RuntimeError, ValueError) as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    prompt = soru or (
        "Bu görseli analiz et. Metinleri (OCR), UI bileşenlerini, hata mesajlarını, "
        "buton/alan konumlarını (yaklaşık x,y veya bölge) ve yerleşimi Türkçe özetle."
    )
    agir = (
        model in {config.PLANNER_ESCALATION, config.EXECUTOR_ESCALATION}
        or model.startswith(("gemma4", "claude-coder"))
    )
    ctx = min(config.NUM_CTX, config.ESCALATION_NUM_CTX) if agir else config.NUM_CTX
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt, "images": [b64]}],
        "stream": False,
        "keep_alive": config.ESCALATION_KEEP_ALIVE if agir else config.KEEP_ALIVE,
        "options": {"temperature": 0.2, "num_predict": 1200, "num_ctx": ctx},
    }
    if model.startswith("gemma4") or model in {"gemma4-claude:latest", "claude-coder:latest"}:
        body["think"] = config.OLLAMA_THINKING
    try:
        req = urllib.request.Request(
            getattr(config, "OLLAMA_URL", "http://localhost:11434/api/chat"),
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = (data.get("message") or {}).get("content") or data.get("response") or ""
        return json.dumps({"basarili": True, "model": model, "analiz": content}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({
            "hata": str(e),
            "model": model,
            "oneri": "Ollama'da vision destekli model çekin (ör. llava veya gemma4 multimodal).",
        }, ensure_ascii=False)


@arac("Masaüstü veya ADB cihaz ekran görüntüsü alır; isteğe bağlı analiz eder.",
      grup="vision", anahtar=("ekran", "screenshot", "ekrangoruntusu", "grim", "scrot"),
      parametreler={"dosya_yolu": "PNG yolu", "kaynak": "masaustu|adb", "analiz": "true ise vision analiz"})
def ekran_goruntusu_al(dosya_yolu: str = "ekran.png", kaynak: str = "masaustu", analiz: bool = False) -> str:
    yol = _android_output_path(dosya_yolu)
    kaynak = (kaynak or "masaustu").lower()
    if kaynak == "adb":
        return adb_ekran_goruntusu(str(yol)) if not analiz else (
            lambda: (lambda r: (
                json.dumps({**json.loads(r), **json.loads(resim_analiz_et(str(yol)))}, ensure_ascii=False)
                if json.loads(r).get("basarili") else r
            ))(adb_ekran_goruntusu(str(yol)))
        )()

    tools = [
        ["grim", str(yol)],
        ["scrot", str(yol)],
        ["gnome-screenshot", "-f", str(yol)],
        ["import", "-window", "root", str(yol)],
    ]
    for cmd in tools:
        if shutil.which(cmd[0]):
            _run(cmd, timeout=20)
            if yol.is_file() and yol.stat().st_size > 100:
                out = {"basarili": True, "dosya": str(yol), "arac": cmd[0]}
                if analiz:
                    out["analiz"] = json.loads(resim_analiz_et(str(yol))).get("analiz")
                return json.dumps(out, ensure_ascii=False)
    # PIL/MSS fallback
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        img.save(str(yol))
        out = {"basarili": True, "dosya": str(yol), "arac": "PIL.ImageGrab"}
        if analiz:
            out["analiz"] = json.loads(resim_analiz_et(str(yol))).get("analiz")
        return json.dumps(out, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"hata": f"ekran görüntüsü alınamadı: {e}", "oneri": "grim/scrot/gnome-screenshot kur"}, ensure_ascii=False)


@arac("Referans ekran/resim veya projeden UI yapısı çıkarır; benzer özgün iskelet önerir/yazar.",
      grup="vision", anahtar=("arayüz", "arayuz", "ui", "benzer", "layout", "wireframe"),
      parametreler={
          "referans": "Resim yolu veya proje klasörü",
          "hedef_klasor": "Çıktı klasörü",
          "dil": "qml|flutter|react|html|pyside6",
          "yaz": "true ise dosya yaz",
      })
def arayuz_ve_yapi_benzeri_kur(referans: str, hedef_klasor: str = "ui_benzer", dil: str = "qml", yaz: bool = True) -> str:
    ref = Path(referans).expanduser()
    analiz = None
    if ref.is_file() and ref.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        analiz = json.loads(resim_analiz_et(str(ref),
            "UI bileşen hiyerarşisi, layout (satır/sütun), renkler, buton/metin alanları ve konumları listele."))
    elif ref.is_dir():
        # mevcut ui dosyalarından özet
        from ..memory import ozet_cikar
        parcalar = []
        for pat in ("*.qml", "*.dart", "*.tsx", "*.jsx", "*.html"):
            for f in list(ref.rglob(pat))[:12]:
                try:
                    parcalar.append(ozet_cikar(f, f.read_text(encoding="utf-8", errors="ignore")[:8000]))
                except Exception:
                    pass
        analiz = {"analiz": "\n".join(parcalar), "basarili": True}
    else:
        return json.dumps({"hata": "referans dosya/klasör geçersiz"}, ensure_ascii=False)

    dil = (dil or "qml").lower()
    hedef = _android_output_path(hedef_klasor) if yaz else Path(hedef_klasor).expanduser()
    if yaz:
        hedef.mkdir(parents=True, exist_ok=True)
    iskelet = {}
    if dil == "qml":
        iskelet["main.qml"] = (
            'import QtQuick 2.15\nimport QtQuick.Controls 2.15\nimport QtQuick.Layouts 1.15\n\n'
            'ApplicationWindow {\n    visible: true; width: 960; height: 640; title: qsTr("UI")\n'
            '    header: ToolBar { RowLayout { anchors.fill: parent; Label { text: title; font.bold: true } } }\n'
            '    RowLayout {\n        anchors.fill: parent; anchors.margins: 12; spacing: 12\n'
            '        Frame { Layout.preferredWidth: 220; ColumnLayout { anchors.fill: parent; anchors.margins: 8\n'
            '            Repeater { model: ["Özet","Ürünler","Sepet","Ayarlar"]; delegate: Button { text: modelData; Layout.fillWidth: true } } } }\n'
            '        Frame { Layout.fillWidth: true; Layout.fillHeight: true; ColumnLayout {\n'
            '            Label { text: "İçerik"; font.pixelSize: 18 }\n'
            '            ListView { Layout.fillHeight: true; model: 5; delegate: ItemDelegate { text: "Öğe " + index } }\n'
            '        } }\n    }\n}\n'
        )
    elif dil == "flutter":
        iskelet["lib/main.dart"] = (
            "import 'package:flutter/material.dart';\nvoid main() => runApp(const MyApp());\n"
            "class MyApp extends StatelessWidget { const MyApp({super.key});\n"
            "  @override Widget build(BuildContext c) => MaterialApp(home: Scaffold(\n"
            "    appBar: AppBar(title: const Text('UI')),\n"
            "    body: Row(children: [NavigationRail(selectedIndex: 0, destinations: const [\n"
            "      NavigationRailDestination(icon: Icon(Icons.home), label: Text('Özet')),\n"
            "      NavigationRailDestination(icon: Icon(Icons.list), label: Text('Liste'))]),\n"
            "      Expanded(child: ListView.builder(itemCount: 8, itemBuilder: (_, i) => ListTile(title: Text('Öğe $i'))))]),\n"
            "  ));\n}\n"
        )
    elif dil in ("react", "html"):
        iskelet["index.html"] = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>UI</title>\n"
            "<style>body{font-family:system-ui;margin:0;display:flex;height:100vh}"
            "nav{width:220px;background:#1e293b;color:#fff;padding:1rem}"
            "main{flex:1;padding:1rem}.card{border:1px solid #e2e8f0;border-radius:8px;padding:1rem;margin:.5rem 0}</style></head>\n"
            "<body><nav><h3>Menü</h3><div>Özet</div><div>Liste</div></nav>"
            "<main><div class='card'>Başlık</div><div class='card'>İçerik alanı</div></main></body></html>\n"
        )
    else:
        iskelet["main.py"] = (
            "# PySide6 iskelet\nfrom PySide6.QtWidgets import QApplication, QMainWindow, QListWidget, QHBoxLayout, QWidget\n"
            "app = QApplication([]); w = QMainWindow(); c = QWidget(); lay = QHBoxLayout(c)\n"
            "lst = QListWidget(); lst.addItems(['Özet','Liste','Ayarlar']); lay.addWidget(lst); w.setCentralWidget(c); w.show(); app.exec()\n"
        )

    yazilan = []
    if yaz:
        for ad, icerik in iskelet.items():
            fp = hedef / ad
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(icerik, encoding="utf-8")
            yazilan.append(str(fp))
    return json.dumps({
        "basarili": True,
        "dil": dil,
        "referans_analiz": (analiz or {}).get("analiz", "")[:2000],
        "yazilan": yazilan,
        "not": "Özgün iskelet; referansın birebir kopyası değil.",
    }, ensure_ascii=False)


# -------------------- Ses --------------------

@arac("Ses kaydı alır; varsa whisper ile metne çevirir veya meta analiz yapar.",
      grup="ses", anahtar=("ses", "kayıt", "kayit", "mikrofon", "whisper", "stt"),
      parametreler={"saniye": "Kayıt süresi", "dosya_yolu": "wav/mp3 yolu", "stt": "true ise konuşma-metin dene"})
def ses_kaydet_ve_isle(saniye: int = 5, dosya_yolu: str = "kayit.wav", stt: bool = False) -> str:
    yol = _android_output_path(dosya_yolu)
    saniye = max(1, min(int(saniye or 5), 120))
    kaydedildi = False
    arac = None
    # arecord
    if shutil.which("arecord"):
        _run(["arecord", "-d", str(saniye), "-f", "cd", str(yol)], timeout=saniye + 10)
        kaydedildi = yol.is_file() and yol.stat().st_size > 100
        arac = "arecord"
    elif shutil.which("ffmpeg"):
        _run(["ffmpeg", "-y", "-f", "alsa", "-i", "default", "-t", str(saniye), str(yol)], timeout=saniye + 15)
        if not (yol.is_file() and yol.stat().st_size > 100):
            _run(["ffmpeg", "-y", "-f", "pulse", "-i", "default", "-t", str(saniye), str(yol)], timeout=saniye + 15)
        kaydedildi = yol.is_file() and yol.stat().st_size > 100
        arac = "ffmpeg"
    elif shutil.which("sox"):
        _run(["sox", "-d", str(yol), "trim", "0", str(saniye)], timeout=saniye + 10)
        kaydedildi = yol.is_file() and yol.stat().st_size > 100
        arac = "sox"

    if not kaydedildi:
        return json.dumps({
            "basarili": False,
            "hata": "Ses kaydı alınamadı",
            "oneri": "arecord (alsa-utils), ffmpeg veya sox kurun; mikrofon izni verin",
        }, ensure_ascii=False)

    meta = {"dosya": str(yol), "boyut": yol.stat().st_size, "arac": arac, "saniye": saniye}
    metin = None
    if stt:
        for cmd in (
            ["whisper", str(yol), "--language", "tr", "--model", "base", "--output_format", "txt"],
            ["whisper-cli", str(yol)],
        ):
            if shutil.which(cmd[0]):
                rr = _run(cmd, timeout=300)
                if rr["basarili"]:
                    metin = rr.get("cikti", "")[:4000]
                    break
                # yanına txt yazmış olabilir
                txt = yol.with_suffix(".txt")
                if txt.is_file():
                    metin = txt.read_text(encoding="utf-8", errors="ignore")[:4000]
                    break
        if metin is None:
            meta["stt_uyari"] = "whisper/whisper-cli bulunamadı; sadece ses dosyası kaydedildi"
    return json.dumps({"basarili": True, **meta, "transkript": metin}, ensure_ascii=False)
