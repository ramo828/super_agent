"""Donanım ve kurulu model envanterine göre model seçimi.

Katmanlar:
 - hafif (~7B): varsayılan plan/exec
 - ağır (12B): tekrar eden doğrulama hatasında, RAM/VRAM'e sığıyorsa yükseltme
Modeller kurulu değilse otomatik indirilmez.
"""
from __future__ import annotations

import os
import re
from typing import Iterable

from . import config as cfg
from . import hardware
from .llm import model_var_mi

# Tahmini VRAM (GB) — grok/ollama etiketlerinden kabaca
_MODEL_VRAM_GB = {
    "qwen2.5:7b": 4.7,
    "qwen2.5-coder:7b": 4.7,
    "qwen2.5-coder:latest": 4.7,
    "qwen2.5-coder-agent:latest": 4.7,
    "qwen25-agent:latest": 4.7,
    "qwen2.5:latest": 4.7,
    "gemma4:12b-it-qat": 7.2,
    "gemma4:12b": 8.0,
    "gemma4-claude:latest": 8.0,
    "claude-coder:latest": 8.0,
    "frob/ternary-bonsai-2.5:latest": 8.3,
}

_HAFI_PLAN = (
    "qwen2.5:7b", "qwen25-agent:latest", "qwen2.5:latest",
)
_HAFI_EXEC = (
    "qwen2.5-coder-agent:latest", "qwen2.5-coder:7b", "qwen2.5-coder:latest",
    "qwen2.5:7b",
)
_AGIR = (
    "gemma4:12b-it-qat", "claude-coder:latest",
    "gemma4-claude:latest", "gemma4:12b", "frob/ternary-bonsai-2.5:latest",
)

VRAM_LIMIT_GB = float(os.getenv("SUPER_AGENT_VRAM_GB", "4.0"))
_ESKALASYON_ENV = os.getenv("SUPER_AGENT_ESKALASYON")


def _vram_tahmini(ad: str) -> float:
    if ad in _MODEL_VRAM_GB:
        return _MODEL_VRAM_GB[ad]
    m = re.search(r"(\d+)\s*b", ad.lower())
    if m:
        b = int(m.group(1))
        if b <= 3:
            return 2.5
        if b <= 7:
            return 4.7
        if b <= 9:
            return 6.0
        if b <= 14:
            return 8.0
        return 12.0
    return 5.0


def _ilk_mevcut(adaylar: Iterable[str]) -> str | None:
    for ad in adaylar:
        if not ad:
            continue
        if model_var_mi(ad):
            return ad
    return None


def _agir_model_yuklenebilir(ad: str, force_large: bool = False) -> bool:
    if not model_var_mi(ad):
        return False
    return hardware.model_can_load(ad, _MODEL_VRAM_GB.get(ad), force_large=force_large)[0]


def _eskalasyon_aktif() -> bool:
    if _ESKALASYON_ENV == "0":
        return False
    if _ESKALASYON_ENV == "1":
        return True
    return any(_agir_model_yuklenebilir(ad) for ad in _AGIR)


def eskalasyon_izin_var_mi() -> bool:
    """Resolve model availability on demand so importing this module has no network or disk effects."""
    return _eskalasyon_aktif()


def varsayilan_plan_model() -> str:
    env = os.getenv("SUPER_AGENT_PLANNER_MODEL")
    if env:
        return env
    return _ilk_mevcut(_HAFI_PLAN) or cfg.PLANNER_MODEL or "qwen2.5:7b"


def varsayilan_exec_model() -> str:
    env = os.getenv("SUPER_AGENT_EXECUTOR_MODEL")
    if env:
        return env
    return _ilk_mevcut(_HAFI_EXEC) or cfg.EXECUTOR_MODEL or "qwen2.5-coder:7b"


def eskalasyon_model(rol: str = "exec") -> str | None:
    """Kurulu ve RAM/VRAM bütçesine sığan ağır modeli seç."""
    if not _eskalasyon_aktif():
        return None
    force_large = _ESKALASYON_ENV == "1"
    env = os.getenv(
        "SUPER_AGENT_PLANNER_ESCALATION" if rol == "plan" else "SUPER_AGENT_EXECUTOR_ESCALATION"
    )
    adaylar = [env] if env else []
    adaylar.extend(_AGIR)
    for ad in adaylar:
        if ad and _agir_model_yuklenebilir(ad, force_large=force_large):
            return ad
    return None


def gorev_agirligi(istek: str, hata_tekrar: int = 0) -> str:
    """hafif | orta | agir"""
    t = (istek or "").lower()
    if hata_tekrar >= 2:
        return "agir"
    skor = 0
    if re.search(r"\b(mimari|architecture|mikroservis|multi[- ]?agent|refactor\s*all)\b", t):
        skor += 2
    if re.search(r"\b(qt|qml|cmake|rust|cargo|flutter)\b", t):
        skor += 1
    if re.search(r"\b(pixel\s*art|128x128|64x64|sprite|pillow|pygame)\b", t):
        skor += 1  # net kod, agir model sart degil
    if len(t) > 400:
        skor += 1
    if skor >= 3:
        return "agir"
    if skor >= 1:
        return "orta"
    return "hafif"


def model_sec(rol: str, istek: str = "", hata_tekrar: int = 0) -> tuple[str, str]:
    """(model_adi, neden) — rol: plan|exec"""
    agirlik = gorev_agirligi(istek, hata_tekrar)
    if rol == "plan":
        if agirlik == "agir" and hata_tekrar >= 2:
            m = eskalasyon_model("plan")
            if m:
                return m, f"eskalasyon plan (hata_tekrar={hata_tekrar}, VRAM~{_vram_tahmini(m):.1f}GB)"
        m = varsayilan_plan_model()
        return m, f"hafif plan (agirlik={agirlik}, VRAM~{_vram_tahmini(m):.1f}GB)"
    # exec
    if agirlik == "agir" and hata_tekrar >= 2:
        m = eskalasyon_model("exec")
        if m:
            return m, f"eskalasyon exec (hata_tekrar={hata_tekrar}, VRAM~{_vram_tahmini(m):.1f}GB)"
    m = varsayilan_exec_model()
    return m, f"hafif exec (agirlik={agirlik}, VRAM~{_vram_tahmini(m):.1f}GB)"


def baslangic_modelleri_ayarla(istek: str = "") -> None:
    """cfg.PLANNER/EXECUTOR_MODEL'i donanima gore ayarla (oturum basi)."""
    p, neden_p = model_sec("plan", istek, 0)
    e, neden_e = model_sec("exec", istek, 0)
    cfg.PLANNER_MODEL = p
    cfg.EXECUTOR_MODEL = e
    if getattr(cfg, "DEBUG", False):
        print(f"[model] plan={p} ({neden_p})")
        print(f"[model] exec={e} ({neden_e})")


def guvenli_yukselt(rol: str, hedef: str | None, etiket: str) -> str | None:
    """Yalnızca kurulu ve RAM/VRAM bütçesine sığan modele yükselt."""
    if not hedef:
        # varsayilan eskalasyon listesinden sec
        hedef = eskalasyon_model("plan" if rol == "PLANNER_MODEL" else "exec")
    if not hedef or not _eskalasyon_aktif():
        return None
    if not _agir_model_yuklenebilir(hedef, force_large=_ESKALASYON_ENV == "1"):
        return None
    return hedef
