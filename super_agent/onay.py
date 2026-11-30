"""Onay seviyeleri ve eylem sınıfları (2.12.0)."""
from __future__ import annotations

from enum import Enum
from pathlib import Path


class EylemSinifi(str, Enum):
    OKU = "oku"
    CALISMA_YAZ = "calisma_yaz"
    AG = "ag"
    SISTEMI_DEGISTIR = "sistemi_degistir"
    INDIRILEN_KOD = "indirilen_kod"


def siniflandir(eylem: str, yol: str | None = None, run_root: Path | None = None) -> EylemSinifi:
    e = (eylem or "").lower()
    if any(k in e for k in ("crontab", "schtasks", "launchctl", "systemctl", "apt install", "pip install -g")):
        return EylemSinifi.SISTEMI_DEGISTIR
    if any(k in e for k in ("curl | sh", "wget | sh", "chmod +x", "indirilen")):
        return EylemSinifi.INDIRILEN_KOD
    if any(k in e for k in ("http://", "https://", "web_ara", "web_getir")):
        return EylemSinifi.AG
    if yol and run_root:
        try:
            Path(yol).resolve().relative_to(Path(run_root).resolve())
            return EylemSinifi.CALISMA_YAZ
        except ValueError:
            # proje veya jobs altında mı?
            s = str(Path(yol).resolve())
            if "/super_agent_jobs/" in s or s.startswith(str(Path.cwd())):
                return EylemSinifi.CALISMA_YAZ
            return EylemSinifi.SISTEMI_DEGISTIR
    return EylemSinifi.OKU


def onay_gerekli_mi(sinif: EylemSinifi) -> bool:
    return sinif in (EylemSinifi.SISTEMI_DEGISTIR, EylemSinifi.INDIRILEN_KOD)


def yol_hapiste_mi(yol: Path, izinli: list[Path]) -> bool:
    r = yol.resolve()
    for kok in izinli:
        try:
            r.relative_to(kok.resolve())
            return True
        except ValueError:
            continue
    return False
