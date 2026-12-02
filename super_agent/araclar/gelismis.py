"""Gelişmiş dosya düzenleme, arama, test ve debug araçları.

2.9.0: tüm yol denetimi guvenlik.yol_guvenli üzerinden; metin_degistir belirsiz (birden çok) eşleşmede
yanlış yeri değiştirmek yerine hata verir; dosya_kopyala eklendi (model sürekli bu aracı çağırıyordu ama yoktu);
dosya_tasi hedefin üzerine sessizce yazmaz.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..guvenlik import yol_guvenli
from ..registry import arac


def _guvenli_yol(yol: str, yazma: bool = False) -> Path:
    return yol_guvenli(yol, yazma=yazma)


def _j(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


_IKILI_METIN = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip", ".gz",
                ".exe", ".dll", ".so", ".pyc", ".mp3", ".mp4", ".bin"}


@arac("Dosyada eski metni yeni metinle değiştirir (nokta atışı düzenleme). eski metin dosyada TAM bir kez geçmeli "
      "(birden çok geçiyorsa daha uzun bağlam ver ya da tumunu=true).",
      grup="cekirdek",
      anahtar=("değiştir", "degistir", "düzenle", "duzenle", "replace", "metin_degistir", "fix"),
      parametreler={"dosya_yolu": "Dosya", "eski": "Bulunacak metin", "yeni": "Yeni metin",
                    "tumunu": "true ise tüm eşleşmeler"})
def metin_degistir(dosya_yolu: str, eski: str, yeni: str, tumunu: bool = False) -> str:
    try:
        yol = _guvenli_yol(dosya_yolu, yazma=True)
        if not yol.is_file():
            return _j({"hata": f"Dosya yok: {yol}"})
        if yol.suffix.lower() in _IKILI_METIN:
            return _j({"hata": f"İkili dosyaya ({yol.suffix}) metin_degistir uygulanamaz", "ikili_koruma": True})
        if not eski:
            return _j({"hata": "eski metin boş olamaz"})
        if eski == yeni:
            return _j({"hata": "eski ve yeni metin aynı; değişiklik yok"})
        icerik = yol.read_bytes()
        encoding = "utf-8-sig" if icerik.startswith(b"\xef\xbb\xbf") else "utf-8"
        try:
            metin = icerik.decode(encoding)
        except UnicodeDecodeError:
            encoding = "cp1254"
            try:
                metin = icerik.decode(encoding)
            except UnicodeDecodeError:
                encoding = "latin-1"
                metin = icerik.decode(encoding)
        adet = metin.count(eski)
        if adet == 0:
            return _j({"hata": "eski metin bulunamadı (boşluk/girinti birebir aynı olmalı); dosya_oku ile gerçek metni gör",
                       "dosya": str(yol)})
        if adet > 1 and not tumunu:
            return _j({"hata": f"eski metin dosyada {adet} kez geçiyor; daha uzun bağlam ver ya da tumunu=true kullan",
                       "dosya": str(yol)})
        yeni_metin = metin.replace(eski, yeni) if tumunu else metin.replace(eski, yeni, 1)
        if yol.suffix.lower() == ".py":
            import ast
            ast.parse(yeni_metin, filename=str(yol))
        elif yol.suffix.lower() == ".json":
            json.loads(yeni_metin)
        yeni_icerik = yeni_metin.encode(encoding)
        with tempfile.NamedTemporaryFile(dir=yol.parent, prefix=f".{yol.name}.", delete=False) as tmp:
            tmp.write(yeni_icerik)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_path = Path(tmp.name)
        os.chmod(tmp_path, yol.stat().st_mode)
        os.replace(tmp_path, yol)
        return _j({"basarili": True, "dosya": str(yol), "degisim": adet if tumunu else 1})
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Proje içinde metin/regex arar; dosya:satır:içerik listesi döner.",
      grup="cekirdek",
      anahtar=("ara", "grep", "kod_ara", "bul", "search"),
      parametreler={"sorgu": "Aranacak metin veya regex", "klasor": "Kök klasör",
                    "regex": "true ise regex", "uzanti": "örn. py,rs,qml (boş=hepsi)"})
def kod_ara(sorgu: str, klasor: str = ".", regex: bool = False, uzanti: str = "") -> str:
    try:
        kok = _guvenli_yol(klasor)
        if not kok.exists():
            return _j({"hata": "klasör yok"})
        if regex:
            try:
                import regex as regex_engine
            except ImportError:
                return _j({"hata": "Zaman aşımlı regex motoru kurulu değil; güvenli arama için regex=false kullan"})
            pat = regex_engine.compile(sorgu)
        else:
            pat = None
        uzantilar = {u.strip().lstrip(".") for u in uzanti.split(",") if u.strip()}
        sonuclar = []
        atlanan_gizli = 0
        atla = {".git", "node_modules", "target", "__pycache__", ".venv", "venv", "dist", "build"}
        for root, dirs, files in os.walk(kok):
            dirs[:] = [d for d in dirs if d not in atla and not d.startswith(".")]
            for fn in files:
                if uzantilar and not any(fn.endswith("." + u) for u in uzantilar):
                    continue
                fp = Path(root) / fn
                try:
                    _guvenli_yol(str(fp))
                except PermissionError:
                    atlanan_gizli += 1
                    continue
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        for i, line in enumerate(f, 1):
                            if regex and len(line) > 4096:
                                return _j({"hata": f"regex satırı 4096 karakter sınırını aştı: {fp}:{i}",
                                           "sinir": "satir_uzunlugu"})
                            ok = bool(pat.search(line[:4096], timeout=0.05)) if pat else (sorgu in line)
                            if ok:
                                sonuclar.append({"dosya": str(fp.relative_to(kok)), "satir": i, "icerik": line.rstrip()[:200]})
                                if len(sonuclar) >= 80:
                                    return _j({
                                        "adet": len(sonuclar),
                                        "sonuclar": sonuclar,
                                        "atlanan_gizli": atlanan_gizli,
                                    })
                except TimeoutError:
                    raise
                except OSError:
                    continue
        return _j({
            "adet": len(sonuclar),
            "sonuclar": sonuclar,
            "atlanan_gizli": atlanan_gizli,
        })
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Dosya siler (sistem yolları ve agent'ın kendi dizinleri engelli).",
      grup="cekirdek",
      anahtar=("sil", "delete", "kaldır", "kaldir"),
      parametreler={"dosya_yolu": "Silinecek dosya"})
def dosya_sil(dosya_yolu: str) -> str:
    try:
        yol = _guvenli_yol(dosya_yolu, yazma=True)
        if not yol.is_file():
            return _j({"hata": "dosya değil veya yok"})
        yol.unlink()
        return _j({"basarili": True, "silinen": str(yol)})
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Dosya veya klasörü taşır/yeniden adlandırır. Hedef varsa ustune_yaz=true gerekir.",
      grup="cekirdek",
      anahtar=("taşı", "tasi", "move", "rename", "yeniden adlandır"),
      parametreler={"kaynak": "Kaynak yol", "hedef": "Hedef yol", "ustune_yaz": "hedef varsa üzerine yaz"})
def dosya_tasi(kaynak: str, hedef: str, ustune_yaz: bool = False) -> str:
    try:
        src = _guvenli_yol(kaynak, yazma=True)
        dst = _guvenli_yol(hedef, yazma=True)
        if not src.exists():
            return _j({"hata": f"kaynak yok: {src}"})
        if src == dst:
            return _j({"hata": "kaynak ve hedef aynı; işlem gereksiz"})
        if dst.exists() and not ustune_yaz:
            return _j({"hata": f"hedef zaten var: {dst} (ustune_yaz=true ile üzerine yaz)"})
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return _j({"basarili": True, "kaynak": str(src), "hedef": str(dst)})
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Dosya veya klasörü kopyalar. Kaynak ve hedef aynıysa hata verir.",
      grup="cekirdek",
      anahtar=("kopyala", "copy", "cp"),
      parametreler={"kaynak": "Kaynak yol", "hedef": "Hedef yol", "ustune_yaz": "hedef varsa üzerine yaz"})
def dosya_kopyala(kaynak: str, hedef: str, ustune_yaz: bool = False) -> str:
    try:
        src = _guvenli_yol(kaynak)
        dst = _guvenli_yol(hedef, yazma=True)
        if not src.exists():
            return _j({"hata": f"kaynak yok: {src}"})
        if src == dst or (dst.exists() and src.exists() and dst.samefile(src)):
            return _j({"hata": "kaynak ve hedef aynı; kopyalama gereksiz (dosya zaten orada)"})
        if dst.exists() and not ustune_yaz:
            return _j({"hata": f"hedef zaten var: {dst} (ustune_yaz=true ile üzerine yaz)"})
        if src.is_dir():
            for entry in src.rglob("*"):
                if entry.is_symlink():
                    return _j({"hata": f"sembolik bağlantı içeren klasör kopyalanamaz: {entry}"})
                _guvenli_yol(str(entry))
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=bool(ustune_yaz))
        else:
            shutil.copy2(src, dst)
        return _j({"basarili": True, "kaynak": str(src), "hedef": str(dst)})
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Derleyici/test çıktısından dosya:satır hatalarını ve özeti çıkarır.",
      grup="cekirdek",
      anahtar=("hata", "parse", "traceback", "debug", "ayikla"),
      parametreler={"cikti": "Ham derleyici/test çıktısı"})
def hata_ayikla_cikti(cikti: str) -> str:
    metin = cikti or ""
    hatalar = []
    for m in re.finditer(
        r"(?P<dosya>[\w./\\-]+\.\w+):(?P<satir>\d+)(?::(?P<kol>\d+))?:?\s*(?P<mesaj>.+)",
        metin,
    ):
        hatalar.append({
            "dosya": m.group("dosya"),
            "satir": int(m.group("satir")),
            "kolon": int(m.group("kol")) if m.group("kol") else None,
            "mesaj": m.group("mesaj").strip()[:300],
        })
    for m in re.finditer(r'File "([^"]+)", line (\d+), in .+\n\s*(.*)', metin):
        hatalar.append({"dosya": m.group(1), "satir": int(m.group(2)), "kolon": None,
                        "mesaj": m.group(3).strip()[:300], "tur": "python_traceback"})
    uniq, seen = [], set()
    for h in hatalar:
        key = (h.get("dosya"), h.get("satir"), h.get("mesaj", "")[:80])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(h)
    return _j({
        "adet": len(uniq),
        "hatalar": uniq[:40],
        "ozet": "; ".join(f"{h['dosya']}:{h['satir']} {h.get('mesaj', '')[:60]}" for h in uniq[:8]),
    })


@arac("Sistemde kurulu derleyici/test araçlarını ve Qt5/Qt6 geliştirme durumunu listeler.",
      grup="cekirdek",
      anahtar=("ortam", "which", "kurulu", "araç", "arac", "qt"),
      parametreler={})
def ortam_ve_arac_kontrol() -> str:
    from ..ortam import arac_bul, qt_durum
    adlar = [
        "python", "python3", "pytest", "ruff", "flake8", "mypy",
        "cargo", "rustc", "go",
        "gcc", "g++", "clang", "clang++", "cmake", "make", "ninja", "gdb", "valgrind", "cppcheck", "clang-tidy",
        "arduino-cli", "pio",
        "node", "npm", "npx", "tsc", "eslint",
        "flutter", "dart", "qmllint", "qmake", "qmake6",
        "mvn", "gradle", "kotlinc", "dotnet",
        "php", "phpunit", "ruby", "rspec", "bash", "shellcheck", "git",
    ]
    durum = {a: arac_bul(a) for a in adlar}
    return _j({"kurulu": {k: v for k, v in durum.items() if v},
               "eksik": [k for k, v in durum.items() if not v],
               "qt": qt_durum()})


@arac("Git status ve diff --stat özeti (cwd veya verilen klasör).",
      grup="cekirdek",
      anahtar=("git", "diff", "status", "degisiklik"),
      parametreler={"klasor": "Git repo kökü"})
def git_durum_ve_diff(klasor: str = ".") -> str:
    try:
        kok = _guvenli_yol(klasor)
        if not shutil.which("git"):
            return _j({"hata": "git kurulu değil"})

        def run(args):
            r = subprocess.run(args, cwd=str(kok), capture_output=True, text=True, timeout=30)
            return r.returncode, (r.stdout or "") + (r.stderr or "")
        c1, st = run(["git", "status", "--short"])
        c2, df = run(["git", "diff", "--stat"])
        c3, br = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
        return _j({
            "basarili": c1 == 0 and c2 == 0,
            "branch": br.strip() if c3 == 0 else "?",
            "status": st[:3000],
            "diff_stat": df[:3000],
        })
    except Exception as e:
        return _j({"hata": str(e)})


@arac("Proje dilini otomatik tanır; uygun build/test/linter komutlarını çalıştırır. Ortam eksikse (kurulu olmayan Qt/cmake) bunu ayrı raporlar.",
      grup="cekirdek",
      anahtar=("test", "build", "derle", "dogrula", "proje_tani", "cargo", "pytest"),
      parametreler={"klasor": "Proje kökü", "derin": "true ise test+linter de çalıştır"})
def proje_tani_ve_test_et(klasor: str = ".", derin: bool = True) -> str:
    from .. import verifier
    try:
        yol = str(_guvenli_yol(klasor))
    except Exception as e:
        return _j({"hata": str(e)})
    rapor = verifier.coklu_dil_dogrula(yol, derin=bool(derin))
    return json.dumps(rapor, ensure_ascii=False, default=str)
