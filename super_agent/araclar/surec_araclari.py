"""Arka plan süreç ve stdlib HTTP araçları (2.11.0)."""
from __future__ import annotations

from ..registry import arac
from ..surec import (
    http_istek_stdlib as _http,
    surec_baslat as _surec_baslat,
    surec_durdur as _surec_durdur,
    surec_durum as _surec_durum,
    surec_girdi_gonder as _surec_girdi,
    surec_log as _surec_log,
)


@arac(
    "Uzun süren komutu arka planda başlatır (uvicorn, airodump-ng, tcpdump, curl -N, ping, tail -f...). "
    "hazir_mod: 'hemen' (varsayılan, hazır sinyali yoksa hemen dön), 'port', 'regex'. "
    "etkilesimli=True ile stdin açık (surec_girdi_gonder için). komut_calistir ile sunucu BAŞLATMA.",
    grup="surec",
    anahtar=("sunucu", "uvicorn", "flask", "http.server", "npm start", "runserver", "arka plan",
             "surec", "başlat", "baslat", "airodump", "tcpdump", "izle", "yakala", "dinle"),
    parametreler={
        "komut": "Başlatılacak kabuk komutu",
        "cwd": "Çalışma dizini (varsayılan aktif proje)",
        "hazir_port": "Bu port açılınca hazır say",
        "hazir_regex": "Log'da bu regex görünce hazır say",
        "hazir_zaman_asimi": "port/regex bekleme üst sınırı (sn)",
        "hazir_mod": "hemen | port | regex",
        "etkilesimli": "True ise stdin PIPE (girdi gönderilebilir)",
    },
)
def surec_baslat(
    komut: str,
    cwd: str = "",
    hazir_port: int = 0,
    hazir_regex: str = "",
    hazir_zaman_asimi: int = 30,
    hazir_mod: str = "",
    etkilesimli: bool = False,
) -> str:
    return _surec_baslat(
        komut, cwd=cwd, hazir_port=hazir_port, hazir_regex=hazir_regex,
        hazir_zaman_asimi=hazir_zaman_asimi, hazir_mod=hazir_mod, etkilesimli=etkilesimli,
    )


@arac("Arka plan süreç logunun son satırlarını okur.", grup="surec",
      anahtar=("surec", "log", "sunucu"),
      parametreler={"surec_id": "surec_baslat id", "son_n": "Kaç satır"})
def surec_log(surec_id: str, son_n: int = 80) -> str:
    return _surec_log(surec_id, son_n=son_n)


@arac("Çalışan arka plan süreçlerini listeler.", grup="surec",
      anahtar=("surec", "durum", "sunucu"),
      parametreler={"surec_id": "Boşsa tümü"})
def surec_durum(surec_id: str = "") -> str:
    return _surec_durum(surec_id)


@arac("Arka plan sürecini SIGTERM sonra SIGKILL ile durdurur.", grup="surec",
      anahtar=("surec", "durdur", "kapat", "sunucu"),
      parametreler={"surec_id": "surec_baslat id"})
def surec_durdur(surec_id: str) -> str:
    return _surec_durdur(surec_id)


@arac(
    "Etkileşimli (etkilesimli=True) başlatılmış sürece stdin üzerinden metin gönderir.",
    grup="surec",
    anahtar=("surec", "girdi", "stdin", "yaz", "enter", "input"),
    parametreler={
        "surec_id": "surec_baslat id",
        "metin": "Gönderilecek metin",
        "yeni_satir": "Sonuna newline ekle (varsayılan True)",
    },
)
def surec_girdi_gonder(surec_id: str, metin: str, yeni_satir: bool = True) -> str:
    return _surec_girdi(surec_id, metin, yeni_satir=yeni_satir)


@arac(
    "stdlib urllib ile HTTP isteği. Basit doğrulama için curl yerine bunu tercih et.",
    grup="surec",
    anahtar=("http", "istek", "request", "endpoint", "api", "doğrula", "dogrula"),
    parametreler={
        "url": "Hedef URL", "method": "GET/POST/...", "json_veri": "JSON gövde",
        "headers": "Başlıklar JSON", "zaman_asimi": "Saniye", "yeniden_deneme": "Deneme sayısı",
    },
)
def http_istek_stdlib(url: str, method: str = "GET", json_veri: str = "", headers: str = "",
                      zaman_asimi: float = 10, yeniden_deneme: int = 3) -> str:
    return _http(url, method=method, json_veri=json_veri, headers=headers,
                 zaman_asimi=zaman_asimi, yeniden_deneme=yeniden_deneme)
