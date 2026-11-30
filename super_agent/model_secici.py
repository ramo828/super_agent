"""Donanim-farkinda model secimi (4 GB VRAM / 16 GB RAM varsayilan).

Katmanlar:
  - hafif (~7B, ~4-5 GB): varsayilan plan/exec
  - agir (12B+): yalnizca 2 basarisiz deneme veya cok-bilesenli mimari
Ayni anda iki agir model yuklenmez; is bitince hafif modele donulur.
"""
from __future__ import annotations

import os
import re
from typing import Iterable

from . import config as cfg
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
    "gemma4-claude:latest": 7.5,
    "claude-coder:latest": 7.5,
}

_HAFI_PLAN = (
    "qwen2.5:7b", "qwen25-agent:latest", "qwen2.5:latest",
)
_HAFI_EXEC = (
    "qwen2.5-coder:7b", "qwen2.5-coder:latest", "qwen2.5-coder-agent:latest",
    "qwen2.5:7b",
)
_AGIR = (
    "gemma4-claude:latest", "claude-coder:latest",
    "gemma4:12b-it-qat", "gemma4:12b",
)

VRAM_LIMIT_GB = float(os.getenv("SUPER_AGENT_VRAM_GB", "4.0"))
# 4 GB kartta 12B model riskli; eskalasyon varsayilan KAPALI, acikca acilmali
ESKALASYON_IZIN = os.getenv("SUPER_AGENT_ESKALASYON", "0") == "1"
AGIR_ESIK_GB = float(os.getenv("SUPER_AGENT_AGIR_ESIK_GB", "6.0"))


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


def _ilk_mevcut(adaylar: Iterable[str], vram_limit: float | None = None) -> str | None:
    lim = VRAM_LIMIT_GB if vram_limit is None else vram_limit
    for ad in adaylar:
        if not ad:
            continue
        if _vram_tahmini(ad) > lim + 0.3 and lim < AGIR_ESIK_GB:
            # 4 GB kartta 12B'yi varsayilan aday listesinden ele
            continue
        if model_var_mi(ad):
            return ad
    return None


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
    """Agir model; VRAM yetmiyorsa veya ESKALASYON_IZIN yoksa None.

    4 GB kartta varsayilan None (kullanici SUPER_AGENT_ESKALASYON=1 ile acar).
    """
    if not ESKALASYON_IZIN and VRAM_LIMIT_GB < AGIR_ESIK_GB:
        return None
    env = os.getenv(
        "SUPER_AGENT_PLANNER_ESCALATION" if rol == "plan" else "SUPER_AGENT_EXECUTOR_ESCALATION"
    )
    adaylar = [env] if env else []
    adaylar.extend(_AGIR)
    # Agir model icin limiti yukselt (kullanici bilerek acti)
    lim = max(VRAM_LIMIT_GB, AGIR_ESIK_GB + 2)
    return _ilk_mevcut([a for a in adaylar if a], vram_limit=lim)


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
    """Yalnizca model kurulu ve VRAM politikasi uygunsa yukselt; aksi halde None."""
    if not hedef:
        # varsayilan eskalasyon listesinden sec
        hedef = eskalasyon_model("plan" if rol == "PLANNER_MODEL" else "exec")
    if not hedef:
        return None
    if not model_var_mi(hedef):
        return None
    if _vram_tahmini(hedef) > VRAM_LIMIT_GB + 0.5 and not ESKALASYON_IZIN:
        return None
    return hedef
