"""Selenium ile tarayıcı gezintisi + form doldurma. selenium kurulu değilse anlaşılır hata döner."""
import json
import time
from pathlib import Path

from ..learner import dokuman_ogren
from ..registry import arac

_driver = None
ANAHTAR = ("selenium", "tarayıcı", "tarayici", "browser", "gezin", "tıkla", "tikla", "chrome", "firefox",
           "giriş yap", "login", "js ", "form", "doldur", "submit", "gönder", "gonder")


def _hata(m: str) -> str:
    return json.dumps({"hata": m}, ensure_ascii=False)


def _surucu(gorunmez: bool = True):
    global _driver
    if _driver is not None:
        return _driver
    try:
        from selenium import webdriver
    except ImportError:
        raise RuntimeError("selenium kurulu değil: 'pip install selenium' (Chrome veya Firefox da gerekli).")
    hatalar = []
    for ad in ("chrome", "firefox"):
        try:
            if ad == "chrome":
                o = webdriver.ChromeOptions()
                if gorunmez:
                    o.add_argument("--headless=new")
                o.add_argument("--no-sandbox")
                o.add_argument("--disable-gpu")
                o.add_argument("--window-size=1280,900")
                o.add_argument("--disable-dev-shm-usage")
                _driver = webdriver.Chrome(options=o)
            else:
                o = webdriver.FirefoxOptions()
                if gorunmez:
                    o.add_argument("-headless")
                _driver = webdriver.Firefox(options=o)
            _driver.set_page_load_timeout(45)
            _driver.implicitly_wait(3)
            return _driver
        except Exception as e:
            hatalar.append(f"{ad}: {str(e)[:120]}")
    raise RuntimeError("Tarayıcı başlatılamadı: " + " | ".join(hatalar))


def _sayfa_ozeti(d, maks: int = 4000) -> dict:
    from selenium.webdriver.common.by import By
    metin = d.find_element(By.TAG_NAME, "body").text
    return {"url": d.current_url, "baslik": d.title, "toplam_karakter": len(metin), "icerik": metin[:maks]}


@arac("Tarayıcıda (Selenium) bir adresi açar ve sayfa metnini döner.", grup="tarayici", anahtar=ANAHTAR,
      parametreler={"url": "Açılacak adres", "gorunmez": "true: pencere açmadan (headless)"})
def tarayici_ac(url: str, gorunmez: bool = True) -> str:
    try:
        d = _surucu(gorunmez)
        d.get(url)
        time.sleep(1.2)
        o = _sayfa_ozeti(d)
        dokuman_ogren(o["url"], o["icerik"], o["baslik"], importance=0.8)
        return json.dumps(o, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Açık tarayıcı sayfasından metin alır (css verilirse sadece o öğenin metnini).", grup="tarayici", anahtar=ANAHTAR,
      parametreler={"css": "CSS seçici (boşsa tüm sayfa)"})
def tarayici_metin(css: str = "") -> str:
    try:
        from selenium.webdriver.common.by import By
        d = _surucu()
        if css:
            return json.dumps({"icerik": "\n".join(e.text for e in d.find_elements(By.CSS_SELECTOR, css))[:4000]}, ensure_ascii=False)
        return json.dumps(_sayfa_ozeti(d), ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Tarayıcıda CSS seçiciyle bir öğeye tıklar.", grup="tarayici", anahtar=ANAHTAR, parametreler={"css": "CSS seçici"})
def tarayici_tikla(css: str) -> str:
    try:
        from selenium.webdriver.common.by import By
        d = _surucu()
        d.find_element(By.CSS_SELECTOR, css).click()
        time.sleep(1.0)
        return json.dumps({"basarili": True, "url": d.current_url, "baslik": d.title}, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Tarayıcıda bir alana metin yazar (enter=true ise Enter'a basar).", grup="tarayici", anahtar=ANAHTAR,
      parametreler={"css": "CSS seçici", "metin": "Yazılacak metin", "enter": "Enter'a bas"})
def tarayici_yaz(css: str, metin: str, enter: bool = False) -> str:
    try:
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
        d = _surucu()
        e = d.find_element(By.CSS_SELECTOR, css)
        e.clear()
        e.send_keys(metin)
        if enter:
            e.send_keys(Keys.ENTER)
            time.sleep(1.0)
        return json.dumps({"basarili": True, "url": d.current_url}, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Form doldurur. alanlar JSON: {\"css_secici\": \"değer\", ...}. submit_css verilirse formu gönderir.",
      grup="tarayici", anahtar=ANAHTAR,
      parametreler={"alanlar": "JSON sözlük: css_secici -> değer", "submit_css": "Gönder butonunun CSS seçicisi (opsiyonel)"})
def tarayici_form_doldur(alanlar: str, submit_css: str = "") -> str:
    """Birden fazla alanı tek seferde doldurur ve isteğe bağlı gönderir."""
    try:
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import Select
        d = _surucu()
        if isinstance(alanlar, str):
            alanlar = json.loads(alanlar)
        if not isinstance(alanlar, dict):
            return _hata("alanlar bir JSON sözlük olmalı")
        doldurulan = []
        for secici, deger in alanlar.items():
            el = d.find_element(By.CSS_SELECTOR, secici)
            tag = el.tag_name.lower()
            tip = (el.get_attribute("type") or "").lower()
            if tag == "select":
                Select(el).select_by_visible_text(str(deger))
            elif tip in ("checkbox", "radio"):
                if str(deger).lower() in ("1", "true", "evet", "on", "yes"):
                    if not el.is_selected():
                        el.click()
                else:
                    if el.is_selected():
                        el.click()
            else:
                el.clear()
                el.send_keys(str(deger))
            doldurulan.append(secici)
        sonuc = {"basarili": True, "doldurulan": doldurulan, "url": d.current_url}
        if submit_css:
            d.find_element(By.CSS_SELECTOR, submit_css).click()
            time.sleep(1.5)
            sonuc["url"] = d.current_url
            sonuc["baslik"] = d.title
            sonuc["gonderildi"] = True
        return json.dumps(sonuc, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Açık sayfadaki form alanlarını (input/select/textarea) listeler.", grup="tarayici", anahtar=ANAHTAR)
def tarayici_form_alanlari() -> str:
    try:
        from selenium.webdriver.common.by import By
        d = _surucu()
        alanlar = []
        for el in d.find_elements(By.CSS_SELECTOR, "input, select, textarea"):
            if not el.is_displayed():
                continue
            alanlar.append({
                "tag": el.tag_name,
                "type": el.get_attribute("type") or "",
                "name": el.get_attribute("name") or "",
                "id": el.get_attribute("id") or "",
                "placeholder": el.get_attribute("placeholder") or "",
                "css": f"#{el.get_attribute('id')}" if el.get_attribute("id") else (
                    f"[name='{el.get_attribute('name')}']" if el.get_attribute("name") else el.tag_name
                ),
            })
        return json.dumps({"alanlar": alanlar[:40]}, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Açık sayfadaki bağlantıları (metin + href) listeler.", grup="tarayici", anahtar=ANAHTAR, parametreler={"adet": "En fazla kaç bağlantı"})
def tarayici_baglantilar(adet: int = 30) -> str:
    try:
        from selenium.webdriver.common.by import By
        d = _surucu()
        liste = [{"metin": a.text.strip()[:60], "href": a.get_attribute("href")}
                 for a in d.find_elements(By.TAG_NAME, "a") if a.get_attribute("href")]
        return json.dumps({"baglantilar": liste[:adet]}, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Tarayıcı sayfasının ekran görüntüsünü PNG olarak kaydeder.", grup="tarayici", anahtar=ANAHTAR, parametreler={"yol": "Kaydedilecek dosya"})
def tarayici_ekran_goruntusu(yol: str = "ekran.png") -> str:
    try:
        d = _surucu()
        Path(yol).expanduser().parent.mkdir(parents=True, exist_ok=True)
        d.save_screenshot(str(Path(yol).expanduser()))
        return json.dumps({"basarili": True, "dosya": str(Path(yol).expanduser().resolve())}, ensure_ascii=False)
    except Exception as e:
        return _hata(str(e))


@arac("Tarayıcıyı kapatır.", grup="tarayici", anahtar=ANAHTAR)
def tarayici_kapat() -> str:
    global _driver
    try:
        if _driver is not None:
            _driver.quit()
        _driver = None
        return json.dumps({"basarili": True}, ensure_ascii=False)
    except Exception as e:
        _driver = None
        return _hata(str(e))
