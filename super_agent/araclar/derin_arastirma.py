"""Agent-callable interface for bounded, persistent deep research."""
from __future__ import annotations

import json

from ..deep_research import MAX_DURATION_MINUTES, run_deep_research
from ..registry import arac


@arac(
    "İngilizce ve yerel dilde hedefli sorularla kamuya açık kaynakları araştırır, "
    "sağlayıcılar arasında URL tekrarını önler, kaynakları kalıcı kaydeder ve parçalar "
    "halinde analiz eder. Süre dakika cinsinden üst sınırdır (1-300); yeni kaynak kalmazsa erken durur.",
    grup="web",
    anahtar=("derin araştır", "derin arastir", "deep research", "uzun araştır", "uzun arastir"),
    parametreler={
        "konu": "Araştırma konusu veya kullanıcının sorusu",
        "dakika": "En fazla 300 dakika; varsayılan 20",
        "arama_motorlari": "auto/all ya da virgülle ayrılmış duckduckgo,google,bing,yandex",
        "duzey": "Yanıtın hedeflediği okur seviyesi",
        "cikti": "İsteğe bağlı rapor yolu; yalnızca workspace içine kaydedilebilir",
    },
)
def derin_arastirma_yurut(
    konu: str,
    dakika: int = 20,
    arama_motorlari: str = "auto",
    duzey: str = "genel okuyucu",
    cikti: str = "",
) -> str:
    if not 1 <= int(dakika) <= MAX_DURATION_MINUTES:
        raise ValueError(f"Research duration must be between 1 and {MAX_DURATION_MINUTES} minutes.")
    engines = [engine.strip() for engine in arama_motorlari.split(",") if engine.strip()]
    result = run_deep_research(
        konu,
        duration_minutes=int(dakika),
        engines=engines or ["auto"],
        level=duzey,
        output_path=cikti or None,
        progress=lambda message: print(f"[deep-research] {message[:900]}", flush=True),
    )
    return json.dumps(result, ensure_ascii=False)