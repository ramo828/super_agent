"""Web sayfası ve belge (pdf, docx, pptx, html, txt...) okuma yardımcıları. Zorunlu ek bağımlılık yok."""
import re
import shutil
import subprocess
import tempfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urldefrag

from . import config
from .guvenlik import yol_guvenli
from .safe_http import get as safe_http_get

GOVDE_ATLA = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "iframe"}
BLOK = {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "pre", "table", "ul", "ol"}


class HtmlAyristirici(HTMLParser):
    """Başlık, düz metin, bağlantılar ve <pre>/<code> bloklarını çıkarır."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.baslik, self.parcalar, self.baglantilar, self.kodlar = "", [], [], []
        self._atla = 0
        self._baslik_icinde = False
        self._pre = 0
        self._pre_metin: list[str] = []
        self._href = None
        self._href_metin: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in GOVDE_ATLA:
            self._atla += 1
        if tag == "title":
            self._baslik_icinde = True
        if tag == "pre":
            self._pre += 1
            self._pre_metin = []
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._href_metin = []
        if tag in BLOK:
            self.parcalar.append("\n")
        if tag in ("h1", "h2", "h3"):
            self.parcalar.append("\n## ")

    def handle_endtag(self, tag):
        if tag in GOVDE_ATLA and self._atla:
            self._atla -= 1
        if tag == "title":
            self._baslik_icinde = False
        if tag == "pre" and self._pre:
            self._pre -= 1
            kod = "".join(self._pre_metin).strip()
            if kod:
                self.kodlar.append(kod)
                self.parcalar.append(f"\n```\n{kod}\n```\n")
        if tag == "a" and self._href:
            self.baglantilar.append((self._href, "".join(self._href_metin).strip()))
            self._href = None
        if tag in BLOK:
            self.parcalar.append("\n")

    def handle_data(self, data):
        if self._baslik_icinde:
            self.baslik += data
            return
        if self._href is not None:
            self._href_metin.append(data)
        if self._pre:
            self._pre_metin.append(data)
            return  # pre içeriği endtag'de eklenir
        if not self._atla:
            self.parcalar.append(data)


def html_ayristir(html: str, taban_url: str = "") -> dict:
    p = HtmlAyristirici()
    try:
        p.feed(html)
    except Exception:
        pass
    metin = re.sub(r"[ \t]+", " ", "".join(p.parcalar))
    metin = re.sub(r"\n\s*\n\s*\n+", "\n\n", metin).strip()
    baglantilar = []
    for href, yazi in p.baglantilar:
        if not href or href.startswith(("javascript:", "mailto:", "#", "tel:")):
            continue
        baglantilar.append((urldefrag(urljoin(taban_url, href))[0], yazi))
    return {"baslik": " ".join(p.baslik.split()), "metin": metin, "baglantilar": baglantilar, "kodlar": p.kodlar}


def indir(url: str, timeout: int | None = None) -> tuple[bytes, str, str]:
    """Public HTTP(S) URL'yi DNS-pinned, yönlendirme ve bayt sınırlarıyla indirir."""
    r = safe_http_get(
        url,
        headers={"User-Agent": config.WEB_USER_AGENT},
        timeout=timeout or config.WEB_TIMEOUT,
        max_bytes=config.WEB_MAKS_BAYT,
        allow_redirects=True,
    )
    r.raise_for_status()
    return r.content, r.headers.get("Content-Type", "").lower(), r.url


def _kodla(veri: bytes) -> str:
    for enc in ("utf-8", "cp1254", "latin-1"):
        try:
            return veri.decode(enc)
        except UnicodeDecodeError:
            continue
    return veri.decode("utf-8", errors="replace")


def _pdf_metin(yol: Path) -> str:
    try:
        from pypdf import PdfReader
        return "\n\n".join((s.extract_text() or "") for s in PdfReader(str(yol)).pages)
    except ImportError:
        pass
    try:
        from PyPDF2 import PdfReader
        return "\n\n".join((s.extract_text() or "") for s in PdfReader(str(yol)).pages)
    except ImportError:
        pass
    try:
        from pdfminer.high_level import extract_text
        return extract_text(str(yol))
    except ImportError:
        pass
    if shutil.which("pdftotext"):
        return subprocess.run(["pdftotext", "-layout", str(yol), "-"], capture_output=True, text=True, timeout=120).stdout
    raise RuntimeError("PDF okumak için 'pip install pypdf' gerekli.")


def _docx_metin(yol: Path) -> str:
    try:
        import docx
        d = docx.Document(str(yol))
        satirlar = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                satirlar.append(" | ".join(c.text for c in row.cells))
        return "\n".join(satirlar)
    except Exception:  # python-docx yok ya da dosya sıra dışı -> saf stdlib yedek
        with zipfile.ZipFile(yol) as z:
            xml = z.read("word/document.xml").decode("utf-8", errors="replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return re.sub(r"<[^>]+>", "", xml)


def _pptx_metin(yol: Path) -> str:
    with zipfile.ZipFile(yol) as z:
        slaytlar = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml", n)),
                          key=lambda n: int(re.findall(r"\d+", n)[-1]))
        return "\n\n".join(f"[Slayt {i}]\n" + " ".join(re.findall(r"<a:t>([^<]*)</a:t>", z.read(n).decode("utf-8", "replace")))
                           for i, n in enumerate(slaytlar, 1))



def _xlsx_metin(yol: Path) -> str:
    """Excel / CSV okuma. openpyxl veya csv stdlib."""
    uz = yol.suffix.lower()
    if uz == ".csv":
        import csv
        satirlar = []
        with open(yol, "r", encoding="utf-8", errors="replace", newline="") as f:
            for i, row in enumerate(csv.reader(f)):
                if i > 200:
                    satirlar.append("... (devamı kesildi)")
                    break
                satirlar.append(" | ".join(str(c) for c in row))
        return "\n".join(satirlar)
    try:
        import openpyxl
        wb = openpyxl.load_workbook(str(yol), read_only=True, data_only=True)
        parcalar = []
        for sheet in wb.worksheets[:8]:
            parcalar.append(f"[Sayfa: {sheet.title}]")
            for i, row in enumerate(sheet.iter_rows(values_only=True)):
                if i > 150:
                    parcalar.append("... (devamı kesildi)")
                    break
                parcalar.append(" | ".join("" if c is None else str(c) for c in row))
        return "\n".join(parcalar)
    except ImportError:
        # zip + xml yedek (çok kaba)
        import zipfile
        try:
            with zipfile.ZipFile(yol) as z:
                shared = ""
                if "xl/sharedStrings.xml" in z.namelist():
                    shared = z.read("xl/sharedStrings.xml").decode("utf-8", "replace")
                return f"(openpyxl yok; ham sharedStrings özeti)\n{re.sub(r'<[^>]+>', ' ', shared)[:8000]}"
        except Exception as e:
            raise RuntimeError(f"Excel okumak için 'pip install openpyxl' gerekli: {e}")

def metin_cikar(kaynak: str) -> dict:
    """URL veya dosya yolundan metin çıkarır.
    Döner: {"baslik", "metin", "kodlar", "baglantilar", "tur", "kaynak"}"""
    kaynak = kaynak.strip()
    if kaynak.startswith(("http://", "https://")):
        veri, ctype, son = indir(kaynak)
        uzanti = Path(son.split("?")[0]).suffix.lower()
        if "pdf" in ctype or uzanti == ".pdf":
            with tempfile.TemporaryDirectory() as gecici_dizin:
                gecici = Path(gecici_dizin) / "indirilen.pdf"
                gecici.write_bytes(veri)
                metin = _pdf_metin(gecici)
            return {"baslik": Path(son).name, "metin": metin, "kodlar": [], "baglantilar": [], "tur": "pdf", "kaynak": son}
        if uzanti in (".docx", ".pptx"):
            with tempfile.TemporaryDirectory() as gecici_dizin:
                gecici = Path(gecici_dizin) / f"indirilen{uzanti}"
                gecici.write_bytes(veri)
                f = _docx_metin if uzanti == ".docx" else _pptx_metin
                metin = f(gecici)
            return {"baslik": Path(son).name, "metin": metin, "kodlar": [], "baglantilar": [], "tur": uzanti[1:], "kaynak": son}
        metin = _kodla(veri)
        if "html" in ctype or "<html" in metin[:2000].lower() or "<body" in metin[:3000].lower():
            h = html_ayristir(metin, son)
            return {"baslik": h["baslik"] or son, "metin": h["metin"], "kodlar": h["kodlar"],
                    "baglantilar": h["baglantilar"], "tur": "html", "kaynak": son}
        return {"baslik": Path(son).name or son, "metin": metin, "kodlar": [], "baglantilar": [], "tur": "metin", "kaynak": son}

    yol = yol_guvenli(kaynak)
    if not yol.is_file():
        raise FileNotFoundError(f"Dosya bulunamadı: {yol}")
    uz = yol.suffix.lower()
    if uz == ".pdf":
        return {"baslik": yol.name, "metin": _pdf_metin(yol), "kodlar": [], "baglantilar": [], "tur": "pdf", "kaynak": str(yol)}
    if uz == ".docx":
        return {"baslik": yol.name, "metin": _docx_metin(yol), "kodlar": [], "baglantilar": [], "tur": "docx", "kaynak": str(yol)}
    if uz == ".pptx":
        return {"baslik": yol.name, "metin": _pptx_metin(yol), "kodlar": [], "baglantilar": [], "tur": "pptx", "kaynak": str(yol)}
    if uz in (".xlsx", ".xlsm", ".csv"):
        return {"baslik": yol.name, "metin": _xlsx_metin(yol), "kodlar": [], "baglantilar": [], "tur": uz.lstrip("."), "kaynak": str(yol)}
    metin = _kodla(yol.read_bytes()[: config.WEB_MAKS_BAYT])
    if uz in (".html", ".htm"):
        h = html_ayristir(metin, yol.as_uri())
        return {"baslik": h["baslik"] or yol.name, "metin": h["metin"], "kodlar": h["kodlar"],
                "baglantilar": h["baglantilar"], "tur": "html", "kaynak": str(yol)}
    return {"baslik": yol.name, "metin": metin, "kodlar": [], "baglantilar": [], "tur": uz.lstrip(".") or "metin", "kaynak": str(yol)}
