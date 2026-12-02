"""Ortam (makine) bilgisi ve hata sınıflandırma.

Amaç: "kod hatası" ile "ortam eksik" (kurulu olmayan Qt/cmake/paket) ayrımını yapmak.
Ortam eksikse LLM ile 12 kez kod yeniden yazmanın anlamı yoktur; kullanıcıya kurulum komutu verilir.
Bu modül HİÇBİR ZAMAN sudo/kurulum komutu çalıştırmaz; yalnızca öneri üretir.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

_QT_BIN_DIZINLERI = (
    "/usr/lib/qt6/bin", "/usr/lib/qt5/bin", "/usr/lib/x86_64-linux-gnu/qt6/bin",
    "/usr/lib/x86_64-linux-gnu/qt5/bin", "/opt/Qt/bin", "/usr/local/Qt/bin",
)
_QT_INCLUDE_ADAYLARI = (
    "/usr/include/x86_64-linux-gnu/qt6", "/usr/include/qt6", "/usr/include/aarch64-linux-gnu/qt6",
    "/usr/include/x86_64-linux-gnu/qt5", "/usr/include/qt5", "/usr/include/aarch64-linux-gnu/qt5",
)
_QT_CMAKE_ADAYLARI = (
    "/usr/lib/x86_64-linux-gnu/cmake", "/usr/lib/cmake", "/usr/lib64/cmake", "/usr/lib/aarch64-linux-gnu/cmake",
)


def arac_bul(ad: str) -> str | None:
    """PATH + yaygın Qt bin dizinlerinde (qmllint, qmake6 vb. PATH'te olmayabilir) arar."""
    p = shutil.which(ad)
    if p:
        return p
    for d in _QT_BIN_DIZINLERI:
        c = Path(d) / ad
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    qtdir = os.getenv("QTDIR")
    if qtdir:
        c = Path(qtdir) / "bin" / ad
        if c.is_file():
            return str(c)
    return None


def _pkg_var(ad: str) -> bool:
    pk = shutil.which("pkg-config")
    if not pk:
        return False
    try:
        return subprocess.run([pk, "--exists", ad], capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def qt_durum() -> dict:
    """Qt5/Qt6 geliştirme dosyaları var mı? (başlıklar / cmake paketi / pkg-config)"""
    d = {"qt6": False, "qt5": False, "qmllint": arac_bul("qmllint") or arac_bul("qmllint6"),
         "qmake": arac_bul("qmake6") or arac_bul("qmake")}
    for sur, pk in (("qt6", "Qt6Core"), ("qt5", "Qt5Core")):
        if _pkg_var(pk):
            d[sur] = True
            continue
        num = sur[-1]
        if any((Path(i) / "QtCore").is_dir() and f"qt{num}" in i for i in _QT_INCLUDE_ADAYLARI):
            d[sur] = True
            continue
        if any((Path(c) / f"Qt{num}").is_dir() for c in _QT_CMAKE_ADAYLARI):
            d[sur] = True
    return d


def dagitim() -> str:
    """apt | dnf | pacman | zypper | bilinmiyor"""
    try:
        txt = Path("/etc/os-release").read_text(encoding="utf-8", errors="ignore").lower()
    except Exception:
        return "bilinmiyor"
    if re.search(r"\b(debian|ubuntu|mint|pop|elementary|kali)\b", txt):
        return "apt"
    if re.search(r"\b(fedora|rhel|centos|rocky|alma)\b", txt):
        return "dnf"
    if re.search(r"\b(arch|manjaro|endeavouros)\b", txt):
        return "pacman"
    if re.search(r"\b(suse|opensuse)\b", txt):
        return "zypper"
    return "bilinmiyor"


# kaynak -> yönetici -> paketler (bilgi tabanı; şablon DEĞİL, yalnızca "bu eksik için hangi paket" eşlemesi)
_PAKETLER: dict[str, dict[str, str]] = {
    "qt6": {"apt": "qt6-base-dev qt6-declarative-dev qml6-module-qtquick qml6-module-qtquick-controls "
                   "qml6-module-qtquick-window qml6-module-qtquick-layouts",
            "dnf": "qt6-qtbase-devel qt6-qtdeclarative-devel", "pacman": "qt6-base qt6-declarative",
            "zypper": "qt6-base-devel qt6-declarative-devel"},
    "qt5": {"apt": "qtbase5-dev qtdeclarative5-dev qml-module-qtquick2 qml-module-qtquick-controls2 "
                   "qml-module-qtquick-window2 qml-module-qtquick-layouts",
            "dnf": "qt5-qtbase-devel qt5-qtdeclarative-devel qt5-qtquickcontrols2-devel",
            "pacman": "qt5-base qt5-declarative qt5-quickcontrols2", "zypper": "libqt5-qtbase-devel libqt5-qtdeclarative-devel"},
    "cmake": {"apt": "cmake", "dnf": "cmake", "pacman": "cmake", "zypper": "cmake"},
    "g++": {"apt": "g++ build-essential", "dnf": "gcc-c++ make", "pacman": "gcc make", "zypper": "gcc-c++ make"},
    "make": {"apt": "make", "dnf": "make", "pacman": "make", "zypper": "make"},
    "cargo": {"apt": "cargo", "dnf": "cargo", "pacman": "rust", "zypper": "cargo"},
    "node": {"apt": "nodejs npm", "dnf": "nodejs npm", "pacman": "nodejs npm", "zypper": "nodejs npm"},
    "go": {"apt": "golang-go", "dnf": "golang", "pacman": "go", "zypper": "go"},
}
_INSTALL_KOMUT = {"apt": "sudo apt install {p}", "dnf": "sudo dnf install {p}", "pacman": "sudo pacman -S {p}",
                  "zypper": "sudo zypper install {p}"}

_PIP_ESLEME = {"cv2": "opencv-python", "PIL": "pillow", "yaml": "pyyaml", "sklearn": "scikit-learn", "bs4": "beautifulsoup4",
               "docx": "python-docx", "PyQt5": "PyQt5", "PyQt6": "PyQt6", "serial": "pyserial"}


def kurulum_onerisi(eksik: str, yonetici: str | None = None) -> str:
    """Bir eksik kalem için kullanıcıya gösterilecek kurulum komutu (ASLA çalıştırılmaz)."""
    yonetici = yonetici or dagitim()
    if eksik.startswith("pip:"):
        return f"pip install {eksik[4:]}"
    paket = _PAKETLER.get(eksik, {}).get(yonetici)
    if paket and yonetici in _INSTALL_KOMUT:
        return _INSTALL_KOMUT[yonetici].format(p=paket)
    return f"'{eksik}' paketini dağıtımınızın paket yöneticisiyle kurun"


def ortam_ozeti() -> str:
    """Prompt'lara eklenecek kısa ortam özeti: hangi derleyici/araç/Qt sürümü kurulu."""
    var, yok = [], []
    for a in ("python3", "ruby", "perl", "bash", "g++", "gcc", "cmake", "make", "ninja",
              "cargo", "go", "node", "npm", "qmake6", "qmake", "qmllint"):
        (var if arac_bul(a) else yok).append(a)
    qt = qt_durum()
    qt_ozet = []
    for k in ("qt6", "qt5"):
        qt_ozet.append(f"{k.upper()}: {'KURULU' if qt[k] else 'YOK'}")
    satir = [f"Kurulu araçlar: {', '.join(var) or '-'}", f"Kurulu olmayanlar: {', '.join(yok) or '-'}", "Qt geliştirme: " + ", ".join(qt_ozet)]
    if not qt["qt6"] and not qt["qt5"]:
        satir.append("UYARI: Qt geliştirme dosyaları bulunamadı; Qt kodu derlenemez (kullanıcıya kurulum komutu verilecek).")
    elif qt["qt5"] and not qt["qt6"]:
        satir.append("NOT: Yalnızca Qt5 kurulu → CMake'te find_package(Qt5 ...) ve QtQuick 2.15 kullan.")
    elif qt["qt6"] and not qt["qt5"]:
        satir.append("NOT: Yalnızca Qt6 kurulu → find_package(Qt6 ...) ve QtQuick (sürümsüz import) kullan.")
    from .hardware import snapshot
    device = snapshot()
    ram = f"{device.ram_available_gb:.1f}/{device.ram_total_gb:.1f} GB" if device.ram_available_gb is not None and device.ram_total_gb is not None else "bilinmiyor"
    vram = f"{device.vram_free_gb:.1f}/{device.vram_total_gb:.1f} GB" if device.vram_free_gb is not None and device.vram_total_gb is not None else "bilinmiyor"
    satir.append(
        f"Cihaz: OS={device.os_name or 'bilinmiyor'} {device.os_release or ''}; "
        f"mimari={device.architecture or 'bilinmiyor'}; mantıksal CPU={device.cpu_count or 'bilinmiyor'}; "
        f"RAM boş/toplam={ram}; GPU={device.gpu_name or 'algılanmadı'}; VRAM boş/toplam={vram}."
    )
    satir.append("Yerel çalışma zamanları: " + (", ".join(device.available_runtimes) or "algılanmadı"))
    return "\n".join(satir)


# ---------------------------------------------------------------- hata sınıflandırma
_HEADER_RE = re.compile(r"fatal error:\s*([\w./+-]+):\s*No such file or directory")
_CMAKE_PAKET_RE = re.compile(r'Could not find a package configuration file provided by "(\w+)"')
_CMAKE_PAKET2_RE = re.compile(r"Failed to find (Qt\d)|find_package\((Qt\d)[^)]*\)\s*.*not found|(Qt\d)\w*\s+not found", re.I)
_PY_MOD_RE = re.compile(r"No module named ['\"]([\w.]+)['\"]")
_KOMUT_YOK_RE = re.compile(r"(?:^|\n)\s*(?:bash: |sh: |/bin/sh: |/bin/bash: )?(?:line \d+: )?([\w.+-]+): (?:command )?not found", re.I)
_LIB_RE = re.compile(r"cannot find -l([\w.+-]+)")
_QML_MODUL_RE = re.compile(r'module "([\w.]+)" (?:is not installed|version [\d.]+ is not installed)', re.I)


def hata_siniflandir(cikti: str, proje_kok: Path | None = None) -> dict:
    """Derleyici/test çıktısını sınıflandırır.

    Döner: {"tur": "ortam"|"kod"|"karisik"|"yok", "eksikler": [anahtar...], "ayrintilar": [str...]}
    'eksikler' anahtarları kurulum_onerisi() ile uyumludur (qt5|qt6|cmake|g++|pip:<paket>...).
    """
    metin = cikti or ""
    eksik: list[str] = []
    ayrinti: list[str] = []

    def ekle(k: str, a: str):
        if k not in eksik:
            eksik.append(k)
        if a not in ayrinti:
            ayrinti.append(a)

    qt = None
    for h in _HEADER_RE.findall(metin):
        # proje içinde varsa kod hatası (include yolu), yoksa sistem başlığı eksik
        if proje_kok and any(True for _ in Path(proje_kok).rglob(Path(h).name)):
            continue
        if h.startswith("Q") or h.lower().startswith("qt"):
            qt = qt or _tercih_qt()
            ekle(qt, f"Qt başlığı bulunamadı: {h}")
        else:
            ekle(f"baslik:{h}", f"sistem başlığı bulunamadı: {h}")
    for p in _CMAKE_PAKET_RE.findall(metin):
        if p.lower().startswith("qt"):
            ekle("qt6" if "6" in p else "qt5" if "5" in p else _tercih_qt(), f"CMake paketi bulunamadı: {p}")
        else:
            ekle(f"cmakepaket:{p}", f"CMake paketi bulunamadı: {p}")
    for m in _CMAKE_PAKET2_RE.findall(metin):
        ad = next((x for x in m if x), "")
        if ad:
            ekle("qt6" if "6" in ad else "qt5", f"Qt bulunamadı: {ad}")
    for mod in _PY_MOD_RE.findall(metin):
        kok = mod.split(".")[0]
        if proje_kok and ((Path(proje_kok) / f"{kok}.py").exists() or (Path(proje_kok) / kok).is_dir()):
            continue
        ekle(f"pip:{_PIP_ESLEME.get(kok, kok)}", f"Python modülü yok: {mod}")
    for k in _KOMUT_YOK_RE.findall(metin):
        if k in ("cmake", "g++", "make", "cargo", "go", "node"):
            ekle(k, f"komut bulunamadı: {k}")
        elif k in ("qmllint", "qmake", "qmake6", "qmlscene", "qml"):
            ekle(_tercih_qt(), f"Qt aracı bulunamadı: {k}")
        else:
            ekle(f"komut:{k}", f"komut bulunamadı: {k}")
    for lib in _LIB_RE.findall(metin):
        ekle(f"kutuphane:{lib}", f"bağlanacak kütüphane yok: -l{lib}")
    for mod in _QML_MODUL_RE.findall(metin):
        ekle(_tercih_qt(), f"QML modülü kurulu değil: {mod}")

    # kod hatası belirtileri (ortam eksikleri dışında)
    kod_izi = bool(re.search(
        r"(error:|Error:|SyntaxError|IndentationError|NameError|TypeError|undefined reference|expected|was not declared|"
        r"does not name a type|Expected token|Unexpected token|ReferenceError|cannot convert|no matching function)", metin))
    if eksik and kod_izi:
        # sadece ortam eksik satırları kod_izi'ni tetiklemiş olabilir: "fatal error: X: No such file" da 'error:' içerir
        kalan = _HEADER_RE.sub("", metin)
        kalan = _CMAKE_PAKET_RE.sub("", kalan)
        kod_gercek = bool(re.search(
            r"(SyntaxError|IndentationError|NameError|TypeError|undefined reference|was not declared|does not name a type|"
            r"Expected token|Unexpected token|ReferenceError|no matching function|expected [^\n]{0,40} before)", kalan))
        tur = "karisik" if kod_gercek else "ortam"
    elif eksik:
        tur = "ortam"
    elif kod_izi or metin.strip():
        tur = "kod"
    else:
        tur = "yok"
    return {"tur": tur, "eksikler": eksik, "ayrintilar": ayrinti}


def _tercih_qt() -> str:
    """Hangi Qt sürümü önerilsin: makinede biri varsa onu, yoksa Qt6."""
    d = qt_durum()
    if d["qt6"]:
        return "qt6"
    if d["qt5"]:
        return "qt5"
    return "qt6"


def cmake_ortam_cakismasi() -> dict:
    """Anaconda/Miniconda PATH ile sistem Qt CMake paketlerinin cakismasini tespit et.

    CMake bazen conda python'unu alip sistem /usr Qt'sini arayinca confuses; veya tersi.
    Bu fonksiyon yalnizca rapor/uyari uretir; PATH degistirmez.
    """
    path = os.environ.get("PATH", "")
    cmake_prefix = os.environ.get("CMAKE_PREFIX_PATH", "")
    conda_prefix = os.environ.get("CONDA_PREFIX") or os.environ.get("CONDA_DEFAULT_ENV")
    path_parts = path.split(":")
    conda_in_path = [p for p in path_parts if "conda" in p.lower() or "anaconda" in p.lower()]
    sys_qt_cmake = any(Path(c).is_dir() for c in _QT_CMAKE_ADAYLARI)
    uyari = []
    if conda_in_path and sys_qt_cmake:
        uyari.append(
            "PATH icinde Anaconda/Miniconda var ve sistem Qt cmake paketleri de mevcut. "
            "CMake karisabilir. Cozum: projeyi derlerken "
            "`env -u CONDA_PREFIX -u CMAKE_PREFIX_PATH PATH=/usr/bin:/bin cmake ...` "
            "veya conda deactivate."
        )
    if cmake_prefix and ("conda" in cmake_prefix.lower() or "anaconda" in cmake_prefix.lower()):
        if sys_qt_cmake:
            uyari.append(
                f"CMAKE_PREFIX_PATH conda'ya isaret ediyor ({cmake_prefix[:120]}). "
                "Sistem Qt kullanmak icin CMAKE_PREFIX_PATH=/usr veya unset edin."
            )
    return {
        "conda_in_path": bool(conda_in_path),
        "conda_prefix": conda_prefix,
        "cmake_prefix_path": cmake_prefix or None,
        "sistem_qt_cmake": sys_qt_cmake,
        "uyarilar": uyari,
        "ortam_eksik_mi": False,  # cakisma != eksik
    }


def derleme_ortam_raporu() -> str:
    """Verifier/onarim icin kisa ortam ozeti."""
    qt = qt_durum()
    cak = cmake_ortam_cakismasi()
    satirlar = [
        f"Qt6={qt.get('qt6')} Qt5={qt.get('qt5')} qmllint={qt.get('qmllint')} qmake={qt.get('qmake')}",
        f"cmake={arac_bul('cmake')} g++={arac_bul('g++') or arac_bul('c++')}",
    ]
    for u in cak.get("uyarilar") or []:
        satirlar.append("UYARI: " + u)
    return "\n".join(satirlar)
