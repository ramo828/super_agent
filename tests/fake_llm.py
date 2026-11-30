"""Test-only FakeLLM. Üretim yolunda kullanılmaz. Çıktı kaynak: fake_llm."""
from __future__ import annotations


class FakeLLM:
    fake = True

    def __init__(self, mode: str = "iyi"):
        self.mode = mode
        self.cagrilar = []

    def __call__(self, sys_p, user_p, *, json_modu=False):
        self.cagrilar.append((sys_p[:40], user_p[:80], json_modu))
        if json_modu and "alt soru" in (sys_p + user_p).lower():
            return [
                {"alt_soru": "What is ownership in Rust?", "sorgular": ["Rust ownership official"]},
                {"alt_soru": "What is the current stable Rust version?", "sorgular": ["Rust stable version"]},
            ]
        if self.mode == "zayif":
            return "TODO kalan kısım aynı. Lorem ipsum dolor sit amet."
        if self.mode == "tekrar":
            c = "Bu cümle bilerek tekrar edilir çünkü test tekrarı ölçer. "
            return "## Bölüm\n\n" + (c * 8)
        # iyi: yeterli uzunlukta, yer tutucusuz
        baslik = "Bölüm"
        for line in user_p.splitlines():
            if line.lower().startswith("başlık:"):
                baslik = line.split(":", 1)[1].strip()
        paragraflar = []
        for i in range(6):
            paragraflar.append(
                f"{baslik} kapsamında temel kavramlar, sahiplik modeli, ödünç alma kuralları "
                f"ve derleme zamanı kontrolleri ele alınır. Örnekler resmi dil kurallarına dayanır "
                f"ve yer tutucu içermez. Parça {i+1}."
            )
        return f"## {baslik}\n\n" + "\n\n".join(paragraflar) + "\n"
