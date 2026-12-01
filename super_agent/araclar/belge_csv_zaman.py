"""2.13 araç kayıtları: belge_olustur, csv_yaz, zamanlama_* — canlı TOOL_MAP."""
from __future__ import annotations

import json
from pathlib import Path

from ..registry import arac


@arac("Markdown/drafts klasöründen DocSpec ile PDF üretir. İçerik dosyadan okunur.",
      grup="belge", anahtar=("pdf", "belge", "kitap", "rapor"),
      parametreler={"kaynak": "md dosyası veya drafts klasörü", "cikti_yolu": "çıktı PDF",
                    "docspec_json": "DocSpec JSON metni", "baslik": "Başlık"})
def belge_olustur(kaynak: str, cikti_yolu: str = "out/belge.pdf", docspec_json: str = "", baslik: str = "Belge") -> str:
    from ..md_pdf import belge_olustur as _b
    from ..docspec import docspec_varsayilan
    spec = docspec_varsayilan()
    if docspec_json:
        try:
            spec.update(json.loads(docspec_json))
        except Exception as e:
            return json.dumps({"hata": f"docspec: {e}"}, ensure_ascii=False)
    return json.dumps(_b(kaynak, cikti_yolu, docspec=spec, baslik=baslik), ensure_ascii=False, default=str)


@arac("Satır listesini CSV dosyasına yazar (utf-8-sig).",
      grup="veri", anahtar=("csv", "tablo", "excel"),
      parametreler={"yol": "çıktı yolu", "satirlar_json": "[{...}]", "kolonlar": "virgülle kolonlar"})
def csv_yaz(yol: str, satirlar_json: str, kolonlar: str = "") -> str:
    from ..csv_arac import csv_yaz as _c
    try:
        satirlar = json.loads(satirlar_json)
    except Exception as e:
        return json.dumps({"hata": str(e)}, ensure_ascii=False)
    kol = [k.strip() for k in kolonlar.split(",") if k.strip()] or None
    return json.dumps(_c(yol, satirlar, kol), ensure_ascii=False)


@arac("Zamanlama planı üretir. onaylandi=false iken sisteme YAZMAZ.",
      grup="sistem", anahtar=("cron", "zamanla", "schedule"),
      parametreler={"ad": "iş adı", "ifade": "her gün 09:00", "script_yolu": "script", "onaylandi": "True ise plan onaylı"})
def zamanlama_olustur(ad: str, ifade: str, script_yolu: str, onaylandi: bool = False) -> str:
    from ..zamanlama import zamanlama_olustur_plan
    from ..onay import siniflandir, onay_gerekli_mi
    sinif = siniflandir("crontab")
    if onay_gerekli_mi(sinif) and not onaylandi:
        plan = zamanlama_olustur_plan(ad, ifade, script_yolu, onaylandi=False)
        plan["onay_gerekli"] = True
        return json.dumps(plan, ensure_ascii=False)
    return json.dumps(zamanlama_olustur_plan(ad, ifade, script_yolu, onaylandi=bool(onaylandi)), ensure_ascii=False)


@arac("Zamanlama silme planı (onay gerekir).", grup="sistem", anahtar=("cron", "zamanla"),
      parametreler={"ad": "iş adı"})
def zamanlama_sil(ad: str) -> str:
    from ..zamanlama import zamanlama_sil_plan
    return json.dumps(zamanlama_sil_plan(ad), ensure_ascii=False)


@arac("Yerel, tek seferlik hatırlatıcı kaydeder. ISO zaman kullan; kayıt kalıcıdır ve agent açıkken bildirilir.",
      grup="sistem", anahtar=("hatırlat", "hatirlat", "reminder", "remind"),
      parametreler={"mesaj": "Hatırlatıcı metni", "zaman": "ISO tarih/saat, ör. 2026-06-18T09:30"})
def hatirlatici_ekle(mesaj: str, zaman: str) -> str:
    from ..reminders import add_reminder
    try:
        result = add_reminder(mesaj, zaman)
    except ValueError as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    result["teslimat"] = "Agent açıkken masaüstü bildirimi veya terminal mesajı."
    return json.dumps(result, ensure_ascii=False)


@arac("Kaydedilmiş hatırlatıcıları listeler.", grup="sistem",
      anahtar=("hatırlatıcılar", "hatirlat", "reminders", "reminder"))
def hatirlatici_listele() -> str:
    from ..reminders import list_reminders
    return json.dumps({"hatirlaticilar": list_reminders()}, ensure_ascii=False)


@arac("Hatırlatıcıyı kimliğiyle siler.", grup="sistem",
      anahtar=("hatırlatıcı sil", "hatirlatici sil", "delete reminder"),
      parametreler={"hatirlatici_id": "Listeden alınan kimlik"})
def hatirlatici_sil(hatirlatici_id: int) -> str:
    from ..reminders import delete_reminder
    return json.dumps({"silindi": delete_reminder(hatirlatici_id), "id": hatirlatici_id}, ensure_ascii=False)
