"""Görev grafiği (DAG) 2.12.0."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable


def dugum(
    id: str,
    tur: str,
    rol: str = "genel",
    girdiler: dict | None = None,
    cikti_yolu: str | None = None,
    kabul_kriteri: str | None = None,
    bagimliliklar: list[str] | None = None,
    durum: str = "bekliyor",
    deneme: int = 0,
    **extra,
) -> dict:
    return {
        "id": id, "tur": tur, "rol": rol,
        "girdiler": girdiler or {},
        "cikti_yolu": cikti_yolu,
        "kabul_kriteri": kabul_kriteri,
        "bagimliliklar": list(bagimliliklar or []),
        "durum": durum, "deneme": deneme,
        **extra,
    }


def dongu_var_mi(dugumler: list[dict]) -> bool:
    """Bağımlılık döngüsü var mı?"""
    graph = {d["id"]: list(d.get("bagimliliklar") or []) for d in dugumler}
    visited, stack = set(), set()

    def dfs(n):
        if n in stack:
            return True
        if n in visited:
            return False
        visited.add(n)
        stack.add(n)
        for m in graph.get(n, []):
            if dfs(m):
                return True
        stack.discard(n)
        return False

    return any(dfs(n) for n in graph)


def yetim_bagimlilik(dugumler: list[dict]) -> list[str]:
    ids = {d["id"] for d in dugumler}
    hatalar = []
    for d in dugumler:
        for b in d.get("bagimliliklar") or []:
            if b not in ids:
                hatalar.append(f"{d['id']} → bilinmeyen {b}")
    return hatalar


def graph_dogrula(g: dict) -> list[str]:
    hatalar = []
    dugumler = g.get("dugumler") or []
    if not dugumler:
        hatalar.append("boş grafik")
    if dongu_var_mi(dugumler):
        hatalar.append("döngülü bağımlılık")
    hatalar.extend(yetim_bagimlilik(dugumler))
    return hatalar


def sablon_kitap(konu: str = "konu", sayfa: int = 30) -> dict:
    return {
        "tur": "kitap",
        "dugumler": [
            dugum("brief", "brief", "planlayici"),
            dugum("alt_soru", "arastirma_plan", "arastirmaci", bagimliliklar=["brief"]),
            dugum("arastir", "arastirma", "arastirmaci", bagimliliklar=["alt_soru"], cikti_yolu="notes/"),
            dugum("iskelet", "plan_iskelet", "planlayici", bagimliliklar=["arastir"]),
            dugum("yaz", "yaz_bolum", "yazar_uzun", bagimliliklar=["iskelet", "arastir"], cikti_yolu="drafts/"),
            dugum("elestir", "elestir", "elestirmen", bagimliliklar=["yaz"]),
            dugum("pdf", "belge_olustur", "genel", bagimliliklar=["elestir"], cikti_yolu="out/kitap.pdf"),
        ],
        "meta": {"konu": konu, "sayfa": sayfa},
    }


def sablon_veri_cikarimi(url: str = "") -> dict:
    return {
        "tur": "veri_cikarimi",
        "dugumler": [
            dugum("brief", "brief", "planlayici"),
            dugum("indir", "web_getir", "arastirmaci", bagimliliklar=["brief"], girdiler={"url": url}),
            dugum("cikar", "cikar_yapisal", "kodlayici", bagimliliklar=["indir"]),
            dugum("csv", "csv_yaz", "genel", bagimliliklar=["cikar"], cikti_yolu="out/veri.csv"),
        ],
    }


def sablon_otomasyon() -> dict:
    return {
        "tur": "otomasyon",
        "dugumler": [
            dugum("brief", "brief", "planlayici"),
            dugum("script_yaz", "script_yaz", "kodlayici", bagimliliklar=["brief"]),
            dugum("dene", "script_calistir", "kodlayici", bagimliliklar=["script_yaz"]),
            dugum("zamanla", "zamanlama_olustur", "genel", bagimliliklar=["dene"]),
        ],
    }


def sablon_kod_projesi() -> dict:
    """Eski faz zinciri geriye uyum."""
    return {
        "tur": "kod_projesi",
        "dugumler": [
            dugum("plan", "plan", "planlayici"),
            dugum("yaz", "proje_yaz", "kodlayici", bagimliliklar=["plan"]),
            dugum("test", "test_ve_debug", "kodlayici", bagimliliklar=["yaz"]),
        ],
    }


def sablon_sec(gorev_turu: str, **kw) -> dict:
    return {
        "kitap": lambda: sablon_kitap(kw.get("konu", "konu"), kw.get("sayfa", 30)),
        "rapor": lambda: sablon_kitap(kw.get("konu", "konu"), kw.get("sayfa", 10)),
        "veri_cikarimi": lambda: sablon_veri_cikarimi(kw.get("url", "")),
        "otomasyon": sablon_otomasyon,
        "kod_projesi": sablon_kod_projesi,
        "sistem": sablon_kod_projesi,
    }.get(gorev_turu, sablon_kod_projesi)()


def hazir_dugumler(dugumler: list[dict]) -> list[dict]:
    durum = {d["id"]: d.get("durum") or "bekliyor" for d in dugumler}
    hazir = []
    for d in dugumler:
        if durum[d["id"]] not in ("bekliyor", "hazir"):
            continue
        bag = d.get("bagimliliklar") or []
        if all(durum.get(b) == "done" for b in bag):
            hazir.append(d)
        elif any(durum.get(b) == "bloke" for b in bag):
            d["durum"] = "bloke"
    return hazir


def graph_yurut(
    graph: dict,
    isleyici: Callable[[dict], tuple[bool, dict]],
    max_paralel: int = 1,
    max_deneme: int = 2,
) -> dict:
    """Bağımsız hazır düğümleri çalıştır; başarısız olan bağımlıları bloke işaretle."""
    dugumler = graph["dugumler"]
    by_id = {d["id"]: d for d in dugumler}

    while True:
        hazir = hazir_dugumler(dugumler)
        # bloke güncellemesi
        for d in dugumler:
            if d.get("durum") in ("done", "bloke", "atlandi"):
                continue
            bag = d.get("bagimliliklar") or []
            if any(by_id.get(b, {}).get("durum") == "bloke" for b in bag):
                d["durum"] = "bloke"

        hazir = [d for d in hazir if d.get("durum") not in ("done", "bloke", "atlandi")]
        if not hazir:
            break

        def _calis(d):
            d["deneme"] = int(d.get("deneme") or 0) + 1
            try:
                ok, meta = isleyici(d)
            except Exception as e:
                ok, meta = False, {"hata": str(e)}
            return d["id"], ok, meta

        with ThreadPoolExecutor(max_workers=max(1, min(max_paralel, len(hazir)))) as pool:
            futures = {pool.submit(_calis, d): d for d in hazir}
            for fut in as_completed(futures):
                did, ok, meta = fut.result()
                d = by_id[did]
                d.setdefault("meta", {}).update(meta or {})
                if ok:
                    d["durum"] = "done"
                elif d["deneme"] < max_deneme:
                    d["durum"] = "bekliyor"  # yeniden denenecek
                else:
                    d["durum"] = "bloke"

        # ilerleme yoksa çık
        if all(d.get("durum") in ("done", "bloke", "atlandi") for d in dugumler):
            break

    return graph
