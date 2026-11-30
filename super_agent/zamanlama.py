"""OS-bağımsız zamanlama komut üretimi (2.12.0). Gerçek sistem kaydı onay kapısı ister."""
from __future__ import annotations

import json
import platform
import shlex
from pathlib import Path


def os_algila() -> str:
    s = platform.system().lower()
    if s.startswith("linux"):
        return "linux"
    if s == "darwin":
        return "macos"
    if s.startswith("win"):
        return "windows"
    return s


def job_klasoru(ad: str, kok: Path | None = None) -> Path:
    root = kok or (Path.home() / "super_agent_jobs")
    return root / ad


def cron_satiri(saat: int, dakika: int, komut: str) -> str:
    return f"{dakika} {saat} * * * {komut}"


def launchd_plist(ad: str, saat: int, dakika: int, komut: str, label: str | None = None) -> str:
    label = label or f"com.superagent.{ad}"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>{label}</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>-c</string><string>{komut}</string></array>
  <key>StartCalendarInterval</key><dict>
    <key>Hour</key><integer>{saat}</integer>
    <key>Minute</key><integer>{dakika}</integer>
  </dict>
  <key>StandardOutPath</key><string>/tmp/{ad}.out.log</string>
  <key>StandardErrorPath</key><string>/tmp/{ad}.err.log</string>
</dict></plist>
"""


def schtasks_komutu(ad: str, saat: int, dakika: int, komut: str) -> str:
    st = f"{saat:02d}:{dakika:02d}"
    return f'schtasks /Create /TN "SuperAgent\\{ad}" /SC DAILY /ST {st} /TR {shlex.quote(komut)}'


def zamanlama_olustur_plan(
    ad: str,
    ifade: str,
    script_yolu: str,
    onaylandi: bool = False,
    os_adi: str | None = None,
) -> dict:
    """Sisteme yazmadan plan üretir. onaylandi=False ise yazma komutları yalnızca öneri."""
    os_adi = os_adi or os_algila()
    # "her gün 09:00" parse
    saat, dakika = 9, 0
    import re
    m = re.search(r"(\d{1,2})[:\.](\d{2})", ifade or "")
    if m:
        saat, dakika = int(m.group(1)) % 24, int(m.group(2)) % 60
    py = str(Path(script_yolu).resolve())
    komut = f"{py}" if py.endswith(".sh") else f"python3 {shlex.quote(py)}"

    plan = {
        "ad": ad,
        "os": os_adi,
        "saat": saat,
        "dakika": dakika,
        "komut": komut,
        "onaylandi": bool(onaylandi),
        "sisteme_yazildi": False,
    }
    if os_adi == "linux":
        plan["cron"] = cron_satiri(saat, dakika, komut)
        plan["yazma_komutu"] = f'(crontab -l 2>/dev/null; echo "{plan["cron"]}") | crontab -'
    elif os_adi == "macos":
        plan["plist"] = launchd_plist(ad, saat, dakika, komut)
        plan["yazma_komutu"] = f"launchctl load ~/Library/LaunchAgents/com.superagent.{ad}.plist"
    else:
        plan["schtasks"] = schtasks_komutu(ad, saat, dakika, komut)
        plan["yazma_komutu"] = plan["schtasks"]

    if not onaylandi:
        plan["uyari"] = "ONAY GEREKLİ: sistem zamanlayıcısına yazılmadı. onaylandi=True ile tekrar çağırın."
        return plan

    # Gerçek yazma bilinçli olarak burada yapılmır — güvenlik: çağıran onay + ayrı adım
    plan["uyari"] = "Plan onaylandı; gerçek crontab/launchd yazımı ayrı güvenlik kapısından geçmeli."
    return plan


def zamanlama_listele_sahte(kayitlar: list[dict] | None = None) -> list[dict]:
    return list(kayitlar or [])


def zamanlama_sil_plan(ad: str, os_adi: str | None = None) -> dict:
    os_adi = os_adi or os_algila()
    if os_adi == "linux":
        return {"ad": ad, "komut": f"crontab -l | grep -v '{ad}' | crontab -", "onay_gerekli": True}
    if os_adi == "macos":
        return {"ad": ad, "komut": f"launchctl unload ~/Library/LaunchAgents/com.superagent.{ad}.plist", "onay_gerekli": True}
    return {"ad": ad, "komut": f'schtasks /Delete /TN "SuperAgent\\{ad}" /F', "onay_gerekli": True}
