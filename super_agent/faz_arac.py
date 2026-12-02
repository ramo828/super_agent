"""Faz → izinli araç kısıtı (2.16). Yürütücü dışı çağrı reddedilir."""
from __future__ import annotations

FAZ_ARAC: dict[str, set[str]] = {
    "arastirma": {
        "web_ara", "web_getir", "ogren", "dosya_oku", "dokuman_tara", "http_istek_stdlib",
    },
    "proje_yaz": {
        "klasor_olustur", "dosya_yaz", "dosya_oku", "metin_degistir", "komut_calistir",
        "proje_tani_ve_test_et",
    },
    "duzenle": {
        "dosya_oku", "dosya_yaz", "metin_degistir", "komut_calistir", "klasor_olustur",
    },
    "test_ve_debug": {
        "komut_calistir", "surec_baslat", "surec_durdur", "surec_log", "surec_durum",
        "http_istek_stdlib", "dosya_oku", "proje_tani_ve_test_et",
    },
    "dokumantasyon_pdf": {
        "dosya_oku", "dosya_yaz", "pdf_olustur", "belge_olustur", "komut_calistir",
    },
    "sistem_gorevi": {
        "komut_calistir", "surec_baslat", "surec_durdur", "surec_log", "surec_durum",
        "surec_girdi_gonder", "http_istek_stdlib", "dosya_oku",
        "hatirlatici_ekle", "hatirlatici_listele", "hatirlatici_sil",
    },
    "hesaplama": {"matematik_hesapla", "farkli_renk_olasiligi"},
}


def arac_izinli_mi(faz: str | None, arac: str) -> tuple[bool, str]:
    if not faz:
        return True, "faz_yok"
    izin = FAZ_ARAC.get(faz)
    if izin is None:
        return True, "faz_bilinmiyor"
    if arac in izin:
        return True, "ok"
    return False, f"bu fazda ({faz}) {arac} yasak; izinliler: {sorted(izin)[:8]}..."
