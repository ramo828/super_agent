"""Çekirdek araçlar: dosya/klasör/komut. Tüm yol ve komut denetimleri guvenlik.py üzerinden geçer.

2.9.0:
- komut_calistir: sudo/GUI/etkileşimli kilitlenme yok (stdin kapalı, süreç grubu öldürülür, pipefail),
  bölünmüş-komut güvenlik denetimi, çıktının başı+sonu korunur (derleyici hatası genelde sondadır)
- dosya_yaz: araç çağrısı JSON'u / "...geri kalan kod" yer tutucusu içeren içerik reddedilir
- dosya_oku/dosya_ara/mevcut_dosyalari_listele/klasor_olustur: aynı yol güvenliği (yalnızca okuma/yazma ayrımıyla)
"""
import json
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path

from . import config
from .guvenlik import komut_tehlikeli_mi, yol_guvenli
from .memory import dosya_hafizasina_yaz

GURULTU_DIZINLERI = {".git", "node_modules", "target", "__pycache__", ".venv", "venv", "build", "dist", ".cache"}

_YER_TUTUCU_RE = re.compile(
    r"(?im)^\s*(?://|#|/\*|--|<!--)[^\n]*?(?:\.\.\.|…)\s*(?:rest|remaining|existing|kalan|devam|aynı|same|diğer)"
    r"|^\s*(?://|#|/\*|<!--)\s*(?:\.\.\.|…)\s*$"
    r"|^\s*(?://|#|/\*|<!--)\s*(?:rest of (?:the )?(?:code|file)|remaining code|existing code|önceki gibi|kodun geri kalanı)"
)


def _json(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


def mevcut_dosyalari_listele(klasor: str = ".", recursive: bool = False) -> str:
    try:
        hedef = yol_guvenli(klasor)
    except PermissionError as e:
        return _json({"hata": str(e)})
    if not hedef.exists():
        return _json({"hata": f"Klasör bulunamadı: {hedef}"})
    ogeler = []
    if recursive:
        for root, dirs, files in os.walk(hedef):
            dirs[:] = sorted(d for d in dirs if d not in GURULTU_DIZINLERI)
            for d in dirs:
                ogeler.append({"yol": str((Path(root) / d).relative_to(hedef)), "tip": "klasör", "boyut": None})
            for f in sorted(files):
                p = Path(root) / f
                try:
                    boyut = p.stat().st_size
                except OSError:
                    boyut = None
                ogeler.append({"yol": str(p.relative_to(hedef)), "tip": "dosya", "boyut": boyut})
    else:
        for p in sorted(hedef.iterdir()):
            ogeler.append({"ad": p.name, "tip": "klasör" if p.is_dir() else "dosya",
                           "boyut": p.stat().st_size if p.is_file() else None})
    return json.dumps({"klasor": str(hedef), "adet": len(ogeler), "ogeler": ogeler[:120]}, ensure_ascii=False, indent=2)


def dosya_oku(dosya_yolu: str, satir_baslangic: int = 1, satir_sayisi: int = 0) -> str:
    try:
        yol = yol_guvenli(dosya_yolu)
    except PermissionError as e:
        return _json({"hata": str(e)})
    if not yol.exists() or not yol.is_file():
        return _json({"hata": f"Dosya bulunamadı: {yol}"})
    try:
        with open(yol, "r", encoding="utf-8", errors="replace") as f:
            satirlar = f.readlines()
        dosya_hafizasina_yaz(yol, "okundu", "".join(satirlar))
        if satir_sayisi <= 0:
            return _json({"dosya": str(yol), "toplam_satir": len(satirlar), "okunan": "tamamı", "icerik": "".join(satirlar)})
        bas = max(0, satir_baslangic - 1)
        return _json({
            "dosya": str(yol),
            "toplam_satir": len(satirlar),
            "okunan_aralik": f"{bas + 1}-{min(bas + satir_sayisi, len(satirlar))}",
            "icerik": "".join(satirlar[bas:bas + satir_sayisi]),
        })
    except Exception as e:
        return _json({"hata": str(e)})


_IKILI_UZANTI = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip", ".gz", ".tar",
    ".7z", ".rar", ".exe", ".dll", ".so", ".dylib", ".o", ".a", ".pyc", ".pyo", ".class",
    ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".wav", ".avi", ".mkv", ".bin", ".dat",
}
_TOOL_ADLARI = {
    "klasor_olustur", "dosya_yaz", "dosya_oku", "dosya_sil", "dosya_ara", "metin_degistir",
    "komut_calistir", "web_ara", "web_getir", "mevcut_dosyalari_listele", "kod_ara", "proje_yaz",
    "surec_baslat", "surec_log", "surec_durum", "surec_durdur", "http_istek_stdlib",
}


def dosya_yaz(dosya_yolu: str, icerik: str, ekle: bool = False) -> str:
    if not dosya_yolu or not str(dosya_yolu).strip():
        return _json({"hata": "dosya_yolu boş olamaz"})
    if icerik is None:
        return _json({"hata": "icerik verilmedi"})
    if not isinstance(icerik, str):
        icerik = str(icerik)
    # Literal tool adi dosya yolu olamaz
    stem = Path(str(dosya_yolu).strip()).name.lower()
    if stem in _TOOL_ADLARI or Path(stem).stem in _TOOL_ADLARI:
        return _json({"hata": f"'{dosya_yolu}' literal araç adı; gerçek proje dosya adı kullan (örn. main.py, draw_heart.py)."})
    # Ikili uzantiya metin yazma YASAK
    suf = Path(str(dosya_yolu)).suffix.lower()
    if suf in _IKILI_UZANTI:
        return _json({
            "hata": f"'{suf}' ikili dosyaya dosya_yaz ile metin yazılamaz. "
                    f"PNG/JPG için Python+Pillow (veya zlib/struct) betiği yazıp komut_calistir ile üret; "
                    f"sonra imza/boyut doğrula.",
            "basarili": False,
            "ikili_koruma": True,
        })
    
    st = icerik.lstrip()
    if st.startswith('{"name"') and '"arguments"' in st[:400]:
        return _json({"hata": "icerik bir araç çağrısı JSON'u gibi görünüyor; dosyanın GERÇEK içeriğini ver."})
    if len(icerik) > 80 and _YER_TUTUCU_RE.search(icerik):
        return _json({"hata": "icerik yer tutucu içeriyor ('...geri kalan kod' vb.). Dosyanın TAMAMINI yaz."})
    try:
        from .task_context import current_task_root
        task_root = current_task_root()
        write_path = Path(dosya_yolu).expanduser()
        if task_root and not write_path.is_absolute():
            write_path = task_root / write_path
        yol = yol_guvenli(write_path if task_root else dosya_yolu, yazma=True)
        yol.parent.mkdir(parents=True, exist_ok=True)
        yeni_icerik = icerik.encode("utf-8")
        if ekle and yol.exists():
            yeni_icerik = yol.read_bytes() + yeni_icerik
        py_compile_durumu = None
        if yol.suffix.lower() == ".py":
            try:
                kaynak = yeni_icerik.decode("utf-8")
                compile(kaynak, str(yol), "exec")
                py_compile_durumu = "ok"
            except (UnicodeDecodeError, SyntaxError) as e:
                return _json({"basarili": False, "dogrulandi": False,
                              "hata": f"Python sözdizimi/encoding doğrulaması başarısız: {e}",
                              "py_compile": "fail"})
        elif yol.suffix.lower() == ".json":
            try:
                json.loads(yeni_icerik.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as e:
                return _json({"basarili": False, "dogrulandi": False,
                              "hata": f"JSON doğrulaması başarısız: {e}"})
        _atomik_dosya_yaz(yol, icerik.encode("utf-8"), ekle)
        if not yol.is_file():
            return _json({"hata": f"Dosya yazıldı sanıldı ama diskte yok: {yol}"})
        dosya_hafizasina_yaz(yol, "eklendi" if ekle else "yazıldı", None if ekle else icerik)
        sonuc = {"basarili": True, "dosya": str(yol), "mod": "eklendi" if ekle else "yazıldı",
                 "boyut": len(icerik), "dogrulandi": True}
        if yol.suffix in (".cpp", ".h", ".hpp", ".c", ".qml", ".js", ".rs", ".go", ".java", ".kt", ".dart")                 and icerik.count("{") != icerik.count("}"):
            sonuc["uyari"] = f"süslü parantez dengesiz ({icerik.count('{')} açık / {icerik.count('}')} kapalı); içerik yarım kalmış olabilir"
        if py_compile_durumu:
            sonuc["py_compile"] = py_compile_durumu
        return _json(sonuc)
    except PermissionError as e:
        return _json({"hata": str(e)})
    except Exception as e:
        return _json({"hata": str(e)})


def klasor_olustur(klasor_yolu: str) -> str:
    """Bir veya birden fazla klasör oluşturur (virgül/noktalı virgül/satır ayrılmış) ve her birini doğrular.
    Göreli yollar PROJECT_ROOT'a bağlanır."""
    if not klasor_yolu or not str(klasor_yolu).strip():
        return _json({"hata": "klasor_yolu boş olamaz"})
    parcalar = [p.strip() for p in re.split(r"[,;\n]+", str(klasor_yolu).strip()) if p.strip()]
    if not parcalar:
        return _json({"hata": "Geçerli klasör yolu bulunamadı"})
    yasak = {
        "klasor", "klasör", "folder", "dir", "directory", "klasörü", "klasoru",
        "proje_yaz", "duzenle", "arastirma", "test_ve_debug", "dokumantasyon_pdf", "proje",
        # literal tool adlari asla klasor/dosya adi olamaz
        "klasor_olustur", "dosya_yaz", "dosya_oku", "dosya_sil", "dosya_ara", "metin_degistir",
        "komut_calistir", "web_ara", "web_getir", "mevcut_dosyalari_listele", "kod_ara",
    }
    sonuclar, hatalar = [], []
    for parca in parcalar:
        if parca.lower() in yasak:
            hatalar.append(f"Geçersiz klasör adı: '{parca}'. Gerçek proje/klasör adını kullan.")
            continue
        try:
            from .task_context import current_task_root
            task_root = current_task_root()
            write_path = Path(parca).expanduser()
            if task_root and not write_path.is_absolute():
                write_path = task_root / write_path
            yol = yol_guvenli(write_path if task_root else parca, yazma=True)
            yol.mkdir(parents=True, exist_ok=True)
        except PermissionError as e:
            hatalar.append(str(e))
            continue
        except Exception as e:
            hatalar.append(f"{parca}: oluşturulamadı ({e})")
            continue
        if not yol.is_dir():
            hatalar.append(f"{yol}: oluşturuldu sanıldı ama diskte yok")
            continue
        sonuclar.append(str(yol))
    if not sonuclar and hatalar:
        return _json({"hata": "; ".join(hatalar), "basarili": False})
    return _json({
        "basarili": True,
        "klasorler": sonuclar,
        "klasor": sonuclar[0] if len(sonuclar) == 1 else sonuclar,
        "dogrulandi": True,
        "cwd": str(config.PROJECT_ROOT),
        "hatalar": hatalar or None,
    })


def _kirp(metin: str, n: int) -> str:
    """Uzun çıktıda başı ve SONU korur (derleyici/test hatası genelde sondadır)."""
    if len(metin) <= n:
        return metin
    bas = n // 3
    return metin[:bas] + f"\n…[{len(metin) - n} karakter atlandı]…\n" + metin[-(n - bas):]


def _sinirli_dosya_oku(dosya, limit: int) -> str:
    dosya.flush()
    boyut = dosya.seek(0, os.SEEK_END)
    if boyut <= limit:
        dosya.seek(0)
        return dosya.read().decode("utf-8", errors="replace")
    bas = limit // 3
    dosya.seek(0)
    ilk = dosya.read(bas)
    dosya.seek(- (limit - bas), os.SEEK_END)
    son = dosya.read(limit - bas)
    return (ilk.decode("utf-8", errors="replace")
            + f"\n…[{boyut - limit} byte atlandı]…\n"
            + son.decode("utf-8", errors="replace"))


def _aktif_proje_cwd() -> Path:
    """Aktif proje klasörü; yoksa PROJECT_ROOT."""
    try:
        from .anlayici import aktif_proje_oku
        bil = aktif_proje_oku() or {}
        yol = bil.get("yol") or bil.get("ad")
        if yol:
            p = Path(yol)
            if not p.is_absolute():
                p = config.PROJECT_ROOT / p
            if p.is_dir():
                return p.resolve()
    except Exception:
        pass
    return Path(config.PROJECT_ROOT).resolve()


def _venv_yollari_rewrite(komut: str, cwd: Path) -> str:
    """Yalnızca komutun executable token'ını venv yoluna çevirir."""
    venv = cwd / ".venv"
    if not (venv / "bin").is_dir():
        return komut
    if ".venv/bin/" in komut or str(venv) in komut:
        return komut
    if re.search(r"\bsource\s+.*activate\b", komut) or re.search(r"\.\s+.*activate\b", komut):
        return komut
    m = re.match(r"^(\s*)(pip3?|python3?|uvicorn)\b", komut)
    if not m:
        return komut
    import shlex
    executable = shlex.quote(str(venv / "bin" / m.group(2)))
    return komut[:m.start(2)] + executable + komut[m.end(2):]


def _atomik_dosya_yaz(yol: Path, icerik: bytes, ekle: bool) -> None:
    if ekle and yol.exists():
        icerik = yol.read_bytes() + icerik
    mode = yol.stat().st_mode if yol.exists() else None
    gecici = None
    try:
        with tempfile.NamedTemporaryFile(dir=yol.parent, prefix=f".{yol.name}.", delete=False) as tmp:
            tmp.write(icerik)
            tmp.flush()
            os.fsync(tmp.fileno())
            gecici = Path(tmp.name)
        if mode is not None:
            os.chmod(gecici, mode)
        os.replace(gecici, yol)
    finally:
        if gecici is not None and gecici.exists():
            gecici.unlink()


def komut_calistir(komut: str, zaman_asimi: int = 0, cwd: str = "") -> str:
    """Kabuk komutu çalıştırır. Sunucu/uzun süreçler için surec_baslat kullan.
    cwd: varsayılan aktif proje klasörü. venv için .venv/bin/python kullan; activate'e güvenme.
    """
    from .surec import sunucu_komutu_mu

    neden = komut_tehlikeli_mi(komut or "")
    if neden:
        return _json({"hata": f"Bu komut güvenlik nedeniyle engellendi: {neden}", "engellendi": True})

    if sunucu_komutu_mu(komut or ""):
        return _json({
            "hata": "Bu komut uzun süre çalışan bir sunucu/servis. "
                    "komut_calistir yerine surec_baslat kullan "
                    "(hazir_port veya hazir_regex ile hazır olmayı bekle, sonra http_istek at, bitince surec_durdur).",
            "sunucu_komutu": True,
            "komut": komut,
            "onerilen_arac": "surec_baslat",
        })

    try:
        zaman_asimi = int(zaman_asimi or config.KOMUT_ZAMAN_ASIMI)
    except (TypeError, ValueError):
        zaman_asimi = config.KOMUT_ZAMAN_ASIMI
    zaman_asimi = max(1, min(zaman_asimi, 900))

    from .task_context import current_task_root
    task_root = current_task_root()
    if task_root:
        task_root = task_root.resolve()
    if cwd and str(cwd).strip():
        cwd_path = Path(cwd).expanduser()
        if not cwd_path.is_absolute():
            cwd_path = (task_root or config.PROJECT_ROOT) / cwd_path
        cwd_path = cwd_path.resolve()
    elif task_root:
        cwd_path = task_root
    else:
        cwd_path = _aktif_proje_cwd()
    if not cwd_path.is_dir():
        return _json({"hata": f"cwd bulunamadı: {cwd_path}"})
    if task_root:
        try:
            cwd_path.relative_to(task_root)
        except ValueError:
            return _json({"hata": "Task-scoped komut çalışma dizini yalnızca geçici görev klasöründe olabilir."})

    komut = _venv_yollari_rewrite(komut or "", cwd_path)

    proc = None
    try:
        from .sandbox import apply_resource_limits, sandbox_command

        sandboxed, env = sandbox_command(
            ["/bin/bash", "-o", "pipefail", "-c", komut],
            cwd_path,
            writable_root=task_root,
        )
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            proc = subprocess.Popen(
                sandboxed,
                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                cwd=str(cwd_path), env=env, start_new_session=True,
                preexec_fn=apply_resource_limits,
            )
            try:
                proc.wait(timeout=zaman_asimi)
                out = _sinirli_dosya_oku(stdout, 6000)
                err = _sinirli_dosya_oku(stderr, 3000)
                return _json({
                    "komut": komut, "cwd": str(cwd_path), "cikis_kodu": proc.returncode,
                    "stdout": out, "stderr": err,
                })
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
                out = _sinirli_dosya_oku(stdout, 3000)
                err = _sinirli_dosya_oku(stderr, 1500)
                return _json({
                    "komut": komut, "cwd": str(cwd_path), "cikis_kodu": 124, "zaman_asimi": True,
                    "stdout": out, "stderr": err,
                    "ipucu": (
                        f"{zaman_asimi}sn içinde bitmedi. Sunucu/servis ise surec_baslat kullan; "
                        "GUI/etkileşimli ise çalıştırma, derleyip doğrula. "
                        "Aynı komutu tekrar deneme — arka plan aracı kullan."
                    ),
                })
    except Exception as e:
        if proc is not None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return _json({"hata": str(e)})


def dosya_ara(klasor: str = ".", desen: str = "*") -> str:
    try:
        hedef = yol_guvenli(klasor)
    except PermissionError as e:
        return _json({"hata": str(e)})
    if not hedef.exists():
        return _json({"hata": "Klasör bulunamadı"})
    bulunan = []
    for root, dirs, files in os.walk(hedef):
        dirs[:] = [d for d in dirs if d not in GURULTU_DIZINLERI]
        for f in files:
            p = Path(root) / f
            if p.match(desen) or Path(f).match(desen):
                bulunan.append(str(p.relative_to(hedef)))
                if len(bulunan) >= 60:
                    return _json({"klasor": str(hedef), "desen": desen, "bulunanlar": bulunan})
    return _json({"klasor": str(hedef), "desen": desen, "bulunanlar": bulunan})


TOOL_MAP = {
    "mevcut_dosyalari_listele": mevcut_dosyalari_listele,
    "dosya_oku": dosya_oku,
    "dosya_yaz": dosya_yaz,
    "klasor_olustur": klasor_olustur,
    "komut_calistir": komut_calistir,
    "dosya_ara": dosya_ara,
}

TOOLS = [
    {"type": "function", "function": {"name": "mevcut_dosyalari_listele", "description": "Klasör listeler. recursive=true ile alt klasörler dahil.", "parameters": {"type": "object", "properties": {"klasor": {"type": "string"}, "recursive": {"type": "boolean"}}, "required": []}}},
    {"type": "function", "function": {"name": "dosya_oku", "description": "Dosya okur. satir_sayisi=0 ile tamamını okur.", "parameters": {"type": "object", "properties": {"dosya_yolu": {"type": "string"}, "satir_baslangic": {"type": "integer"}, "satir_sayisi": {"type": "integer"}}, "required": ["dosya_yolu"]}}},
    {"type": "function", "function": {"name": "dosya_yaz", "description": "Dosyaya TAM içeriği yazar (yer tutucu/'geri kalan kod' yazma). Klasör yoksa oluşturur.", "parameters": {"type": "object", "properties": {"dosya_yolu": {"type": "string"}, "icerik": {"type": "string"}, "ekle": {"type": "boolean"}}, "required": ["dosya_yolu", "icerik"]}}},
    {"type": "function", "function": {"name": "klasor_olustur", "description": "Bir veya birden fazla klasör oluşturur (virgülle ayrılmış). Her yolu doğrular. Göreli yollar çalışma dizinine bağlanır. Literal 'klasor' reddedilir.", "parameters": {"type": "object", "properties": {"klasor_yolu": {"type": "string", "description": "Gerçek klasör yolu veya virgülle ayrılmış yollar (ör: 'proje, proje/src')."}}, "required": ["klasor_yolu"]}}},
    {"type": "function", "function": {"name": "komut_calistir", "description": "Kısa kabuk komutu (derleme, test, pip install...). Sunucu/uvicorn/flask/npm start için KULLANMA — surec_baslat kullan. venv için .venv/bin/python|.venv/bin/pip kullan; source activate sonraki çağrıya taşınmaz. cwd varsayılan aktif proje.", "parameters": {"type": "object", "properties": {"komut": {"type": "string"}, "zaman_asimi": {"type": "integer"}, "cwd": {"type": "string", "description": "Çalışma dizini (varsayılan: aktif proje)"}}, "required": ["komut"]}}},
    {"type": "function", "function": {"name": "dosya_ara", "description": "Dosya adı arar (glob deseni).", "parameters": {"type": "object", "properties": {"klasor": {"type": "string"}, "desen": {"type": "string"}}, "required": ["desen"]}}},
]


# --- Genişletilebilir araç sistemi: yeni araçlar registry üzerinden otomatik eklenir ---
from .registry import ARACLAR, CEKIRDEK, eklentileri_yukle  # noqa: E402

eklentileri_yukle()
GRUP_HARITASI = {ad: "cekirdek" for ad in CEKIRDEK}
for _ad, _k in ARACLAR.items():
    if _ad not in TOOL_MAP:
        TOOL_MAP[_ad] = _k["fn"]
        TOOLS.append(_k["schema"])
        GRUP_HARITASI[_ad] = _k["grup"]
