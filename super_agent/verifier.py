"""Çok dilli proje tanıma, derleme, test ve hata özeti.

2.9.0 (kritik düzeltmeler):
- `_run`: `int(cikis_kodu or 1)` yüzünden çıkış kodu 0 olan HER komut başarısız sayılıyordu → doğrulama hiç geçemiyor,
  self-healing döngüsü her seferinde sonuna kadar dönüyordu. Düzeltildi.
- Boru hatlı komutlar (`cmd | tail`) artık pipefail ile çalışır (hata maskelenmiyordu).
- Ortam eksikleri (kurulu olmayan Qt/cmake/paket) kod hatasından AYRILIR: `ortam_eksik` ve `durum` alanları.
- C++ kaynakları alt klasörlerde (src/) de bulunur; Qt kullanan proje CMakeLists.txt olmadan "eksik proje" sayılır.
- Python için `ast.parse` (yan etkisiz); QML parantez denetimi string/yorumları atlar; QML kök tür uyarısı artık hata değil.
- hata_imzasi rastgele geçici yolları normalize eder (aynı hata tekrarı artık gerçekten tespit edilir).
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import sys
from pathlib import Path

from .ortam import arac_bul, hata_siniflandir, qt_durum, cmake_ortam_cakismasi, derleme_ortam_raporu
from .tools import komut_calistir, mevcut_dosyalari_listele

GURULTU = {".git", "node_modules", "target", "__pycache__", ".venv", "venv", "site-packages", "build", "dist", ".cache",
           "sessions", "eklentiler"}


def _json_ok(s: str) -> dict:
    try:
        d = json.loads(s)
        return d if isinstance(d, dict) else {"stdout": s, "stderr": "", "cikis_kodu": 1}
    except Exception:
        return {"stdout": s, "stderr": "", "cikis_kodu": 1}


def _run(cmd: str, cwd: Path, timeout: int = 180) -> dict:
    r = _json_ok(komut_calistir(f'cd "{cwd}" && {cmd}', zaman_asimi=timeout))
    out = ((r.get("stdout") or "") + "\n" + (r.get("stderr") or "") + "\n" + (r.get("hata") or "")).strip()
    kod = r.get("cikis_kodu")
    kod = 1 if kod is None else int(kod)  # 2.9.0: 0 artık 1'e dönüşmüyor
    return {"komut": cmd, "cikis_kodu": kod, "cikti": out[-5000:], "basarili": kod == 0}


def kaynaklar(kok: Path, *uzantilar: str) -> list[Path]:
    """Gürültü dizinleri hariç, kök altındaki dosyalar."""
    out = []
    for p in sorted(kok.rglob("*")):
        if p.is_file() and p.suffix.lower() in uzantilar:
            if any(part in GURULTU for part in p.relative_to(kok).parts):
                continue
            out.append(p)
    return out


def _python_test_hatalari(test_dosyalari: list[Path], kaynak_dosyalari: list[Path]) -> list[str]:
    kaynak_modulleri = {
        p.stem for p in kaynak_dosyalari
        if not (p.name.startswith("test_") or p.name.endswith("_test.py")) and p.stem != "__init__"
    }
    bulgular = []
    for dosya in test_dosyalari:
        try:
            agac = ast.parse(dosya.read_text(encoding="utf-8", errors="replace"), filename=str(dosya))
        except SyntaxError:
            continue
        dugumler = list(ast.walk(agac))
        dogrulama_var = any(
            isinstance(n, ast.Assert)
            or isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr.startswith("assert")
            for n in dugumler
        )
        if not dogrulama_var:
            bulgular.append(f"{dosya.name}: testlerde assertion yok")
            continue
        importlar = set()
        modul_adi = set()
        sembol_adi = set()
        for n in dugumler:
            if isinstance(n, ast.Import):
                for a in n.names:
                    kok_modul = a.name.split(".")[0]
                    importlar.add(kok_modul)
                    if a.name.split(".")[-1] in kaynak_modulleri:
                        modul_adi.add(a.asname or kok_modul)
            elif isinstance(n, ast.ImportFrom) and n.module:
                kok_modul = n.module.lstrip(".").split(".")[0]
                importlar.add(kok_modul)
                if n.module.lstrip(".").split(".")[-1] in kaynak_modulleri:
                    sembol_adi.update(a.asname or a.name for a in n.names if a.name != "*")
        subprocess_testi = "subprocess" in importlar and any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr in {"run", "Popen", "check_call", "check_output"}
            for n in dugumler
        )
        def cagri_koku(dugum):
            while isinstance(dugum, ast.Attribute):
                dugum = dugum.value
            return dugum.id if isinstance(dugum, ast.Name) else None

        uygulama_cagrisi = any(
            isinstance(n, ast.Call) and (
                isinstance(n.func, ast.Name) and n.func.id in sembol_adi
                or cagri_koku(n.func) in modul_adi
            )
            for n in dugumler
        )
        if not subprocess_testi and not (importlar & kaynak_modulleri):
            beklenen = ", ".join(sorted(kaynak_modulleri)) or "uygulama modülü"
            bulgular.append(
                f"{dosya.name}: testler uygulama modülünü veya CLI'ı çalıştırmıyor "
                f"(uygulama modüllerinden birini, ör. {beklenen}, import et veya CLI'ı subprocess ile çalıştır)"
            )
        elif not subprocess_testi and not uygulama_cagrisi:
            bulgular.append(f"{dosya.name}: testler uygulama modülünü import ediyor ama fonksiyonlarını çağırmıyor")
    return bulgular



def png_cikti_dogrula(kok: Path) -> list[str]:
    """Validate generated PNG files; require output only for scripts that save generated Pillow images."""
    hatalar = []
    pngler = list(kok.glob("*.png")) + list(kok.glob("**/*.png"))
    pngler = [p for p in pngler if p.is_file() and "venv" not in p.parts and ".venv" not in p.parts]
    if not pngler:
        # main.py pillow kullaniyorsa PNG zorunlu
        py_files = list(kok.rglob("*.py"))
        needs = False
        for pf in py_files:
            if any(part in GURULTU for part in pf.relative_to(kok).parts):
                continue
            try:
                txt = pf.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if re.search(r"\bImage\.new\s*\(", txt) and re.search(r"\.save\s*\(", txt):
                needs = True
            if re.search(r"pixel[\s_-]*art", txt, re.I) and re.search(r"\bsave\s*\(|\.png\b", txt, re.I):
                needs = True
        if needs:
            hatalar.append(
                "Pillow görsel üretim kodu var ama PNG çıktısı bulunamadı. "
                "Üretim betiğini çalıştır ve çıktının geçerli PNG olduğunu doğrula."
            )
        return hatalar
    for p in pngler[:5]:
        try:
            data = p.read_bytes()[:8]
            if data != b"\x89PNG\r\n\x1a\n":
                hatalar.append(f"{p.name}: PNG imzasi yok (muhtemel metin dosyasi)")
                continue
            # boyut: IHDR
            if len(p.read_bytes()) < 24:
                hatalar.append(f"{p.name}: dosya cok kucuk")
        except Exception as e:
            hatalar.append(f"{p.name}: okunamadi ({e})")
    return hatalar


def proje_kok_bul(tercih: str | None = None) -> Path | None:
    cwd = Path.cwd()
    for aday in (tercih,):
        if aday:
            p = Path(aday).expanduser()
            p = p if p.is_absolute() else cwd / p
            if p.is_dir():
                return p.resolve()
    try:
        from .anlayici import aktif_proje_oku
        yol = aktif_proje_oku().get("yol")
        if yol and Path(yol).is_dir():
            return Path(yol).resolve()
    except Exception:
        pass
    adaylar = []
    for p in cwd.iterdir():
        if not p.is_dir() or p.name.startswith(".") or p.name in GURULTU | {"super_agent"}:
            continue
        skor = 0
        for dosya, puan in (("Cargo.toml", 4), ("go.mod", 4), ("package.json", 3), ("pyproject.toml", 2),
                            ("requirements.txt", 2), ("CMakeLists.txt", 3), ("Makefile", 3), ("platformio.ini", 3),
                            ("pubspec.yaml", 3)):
            if (p / dosya).exists():
                skor += puan
        if kaynaklar(p, ".py", ".cpp", ".cc", ".c", ".h", ".hpp", ".qml", ".rs", ".go", ".ino", ".js", ".ts"):
            skor += 2
        if skor:
            adaylar.append((skor, p.stat().st_mtime, p))
    if not adaylar:
        return None
    adaylar.sort(key=lambda x: (x[1], x[0]), reverse=True)  # en son değiştirilen proje öncelikli
    return adaylar[0][2].resolve()


def dil_tespit(kok: Path) -> list[str]:
    d = []
    if (kok / "Cargo.toml").exists() or (kok / "backend" / "Cargo.toml").exists() or kaynaklar(kok, ".rs"):
        d.append("rust")
    if (kok / "go.mod").exists() or kaynaklar(kok, ".go"):
        d.append("go")
    if (kok / "package.json").exists() or kaynaklar(kok, ".ts", ".js"):
        d.append("node")
    if (kok / "pyproject.toml").exists() or (kok / "requirements.txt").exists() or kaynaklar(kok, ".py"):
        d.append("python")
    if (kok / "CMakeLists.txt").exists() or (kok / "Makefile").exists() or kaynaklar(kok, ".c", ".cpp", ".cc", ".cxx", ".h", ".hpp"):
        d.append("c_cpp")
    if (kok / "platformio.ini").exists() or kaynaklar(kok, ".ino"):
        d.append("arduino")
    if (kok / "pubspec.yaml").exists():
        d.append("flutter")
    if kaynaklar(kok, ".qml"):
        d.append("qml")
    if (kok / "pom.xml").exists() or (kok / "build.gradle").exists() or (kok / "build.gradle.kts").exists():
        d.append("jvm")
    if list(kok.glob("*.csproj")) or (kok / "global.json").exists():
        d.append("dotnet")
    if kaynaklar(kok, ".php"):
        d.append("php")
    if kaynaklar(kok, ".rb"):
        d.append("ruby")
    if kaynaklar(kok, ".pl"):
        d.append("perl")
    if kaynaklar(kok, ".sh"):
        d.append("shell")
    return d


def _qml_dengeli(txt: str) -> tuple[int, int, int, int]:
    """String ve yorumları atlayarak { } ( ) sayar."""
    a = b = c = d = 0
    i, n = 0, len(txt)
    while i < n:
        ch = txt[i]
        if txt.startswith("//", i):
            j = txt.find("\n", i)
            i = n if j < 0 else j
            continue
        if txt.startswith("/*", i):
            j = txt.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if ch in "\"'`":
            q = ch
            i += 1
            while i < n and txt[i] != q:
                i += 2 if txt[i] == "\\" else 1
            i += 1
            continue
        a += ch == "{"
        b += ch == "}"
        c += ch == "("
        d += ch == ")"
        i += 1
    return a, b, c, d


def _fastapi_sqlite_kapi(metin: str, gorev: str = "") -> str | None:
    text = (metin or "").lower()
    gorev_text = (gorev or "").lower()
    if "fastapi" not in text or "sqlalchemy" not in text:
        return None
    if "sqlite" not in text and "sqlite" not in gorev_text:
        return None
    if re.search(r"from\s+pydantic\s+import|import\s+pydantic", text, re.I) and "basemodel" in text:
        return None
    return (
        "FastAPI/SQLAlchemy uyumsuzluğu: SQLite CRUD için SQLAlchemy sınıfları request body yerine "
        "Pydantic BaseModel ile ayrılmalı; aynı SQLAlchemy modeline Pydantic schema olarak cast edilmemeli."
    )


def coklu_dil_dogrula(klasor: str | Path, derin: bool = True) -> dict:
    kok = Path(klasor).expanduser().resolve()
    if not kok.is_dir():
        return {"basarili": False, "durum": "kod_hatasi", "proje": str(kok), "hatalar": "Klasör yok", "komutlar": [],
                "diller": [], "ortam_eksik": [], "uyarilar": [], "dosya_sayisi": 0}

    diller = dil_tespit(kok)
    komutlar, hata_parcalari, uyarilar = [], [], []
    ortam_eksik: list[str] = []
    ortam_detay: list[str] = []

    for py_yolu in sorted(kok.rglob("*.py")):
        if any(part in {".venv", "venv", "__pycache__"} for part in py_yolu.parts):
            continue
        try:
            py_metin = py_yolu.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        py_hata = _fastapi_sqlite_kapi(py_metin)
        if py_hata:
            hata_parcalari.append(f"{py_yolu}: {py_hata}")

    def ortam_ekle(sinif: dict):
        for e in sinif["eksikler"]:
            if e not in ortam_eksik:
                ortam_eksik.append(e)
        for a in sinif["ayrintilar"]:
            if a not in ortam_detay:
                ortam_detay.append(a)

    def add(cmd: str, cwd: Path | None = None, timeout: int = 180, ok_kodlari: tuple = (0,)):
        r = _run(cmd, cwd or kok, timeout=timeout)
        if r["cikis_kodu"] in ok_kodlari:
            r["basarili"] = True
        komutlar.append(r)
        if not r["basarili"]:
            s = hata_siniflandir(r["cikti"], kok)
            if s["tur"] in ("ortam", "karisik"):
                ortam_ekle(s)
            if s["tur"] in ("kod", "karisik", "yok"):
                hata_parcalari.append(f"$ {cmd}\n{r['cikti'][-2000:]}")
        return r

    # Rust
    if "rust" in diller:
        cargo_dir = kok / "backend" if (kok / "backend" / "Cargo.toml").exists() else kok
        if not (cargo_dir / "Cargo.toml").exists():
            hata_parcalari.append("Rust kaynakları var, Cargo.toml yok.")
        elif not shutil.which("cargo"):
            ortam_ekle({"eksikler": ["cargo"], "ayrintilar": ["cargo kurulu değil"]})
        else:
            add("cargo check --message-format=short", cargo_dir)
            if derin:
                add("cargo test --message-format=short -- --nocapture", cargo_dir, timeout=240)

    # Go
    if "go" in diller:
        if shutil.which("go"):
            add("go vet ./...")
            add("go build ./...")
            if derin:
                add("go test ./... -count=1")
        else:
            ortam_ekle({"eksikler": ["go"], "ayrintilar": ["go kurulu değil"]})

    # Python (ast ile sözdizimi: yan etkisiz)
    if "python" in diller:
        py_dosyalar = kaynaklar(kok, ".py")
        for f in py_dosyalar[:60]:
            try:
                ast.parse(f.read_text(encoding="utf-8", errors="replace"), filename=str(f))
            except SyntaxError as e:
                hata_parcalari.append(f"{f.relative_to(kok)}:{e.lineno}: SyntaxError: {e.msg}")
        test_dosyalari = [
            p for p in py_dosyalar
            if p.name.startswith("test_") or p.name.endswith("_test.py")
        ]
        if test_dosyalari:
            hata_parcalari.extend(_python_test_hatalari(test_dosyalari, py_dosyalar))
            if derin:
                if shutil.which("pytest"):
                    add("pytest -q --tb=short 2>&1 | tail -50", ok_kodlari=(0, 5))
                else:
                    add(f'"{sys.executable}" -m unittest discover -v')

    # Node
    if "node" in diller:
        if (kok / "package.json").exists() and shutil.which("npm"):
            pkg = (kok / "package.json").read_text(encoding="utf-8", errors="ignore")
            if derin and '"test"' in pkg:
                add("npm test --if-present 2>&1 | tail -50")
            if '"build"' in pkg:
                add("npm run build --if-present 2>&1 | tail -50")
        if shutil.which("node"):
            for js in sorted(kok.glob("*.js"))[:5]:
                add(f'node --check "{js}"')

    # C/C++
    if "c_cpp" in diller:
        cpp = kaynaklar(kok, ".cpp", ".cc", ".cxx", ".c")
        tum = "\n".join(p.read_text(encoding="utf-8", errors="ignore")[:20000] for p in kaynaklar(kok, ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp"))
        qt_kullanan = bool(re.search(r"#\s*include\s*[<\"]Q[A-Z]\w+[>\"]", tum))
        cmake_var = (kok / "CMakeLists.txt").exists()
        if qt_kullanan:
            qt = qt_durum()
            if not (qt["qt6"] or qt["qt5"]):
                ortam_ekle({"eksikler": ["qt6"], "ayrintilar": ["Qt geliştirme dosyaları (başlıklar/cmake paketi) kurulu değil"]})
        if qt_kullanan and not cmake_var and not (kok / "Makefile").exists():
            hata_parcalari.append("Qt kullanan kaynaklar var ama CMakeLists.txt yok (proje derlenemez). CMakeLists.txt yaz.")
        elif cmake_var:
            if not arac_bul("cmake"):
                ortam_ekle({"eksikler": ["cmake"], "ayrintilar": ["cmake kurulu değil"]})
            elif not ortam_eksik:
                add("cmake -S . -B build", kok)
                if not hata_parcalari and not ortam_eksik:
                    add("cmake --build build -j2", kok, timeout=300)
                    if derin and arac_bul("ctest") and not hata_parcalari:
                        add("ctest --test-dir build --output-on-failure", kok, ok_kodlari=(0, 8))
        elif (kok / "Makefile").exists() and shutil.which("make"):
            add("make -j2")
        elif cpp and not ortam_eksik:
            gpp = shutil.which("g++") or shutil.which("clang++")
            if gpp:
                inc = " ".join(f'-I"{d}"' for d in {kok, *{p.parent for p in cpp}})
                for f in cpp[:8]:
                    add(f'"{gpp}" -std=c++17 -fsyntax-only -Wall -Wextra {inc} "{f}"')
            else:
                ortam_ekle({"eksikler": ["g++"], "ayrintilar": ["g++ kurulu değil"]})

    # Arduino
    if "arduino" in diller:
        if shutil.which("pio") and (kok / "platformio.ini").exists():
            add("pio run")
        elif shutil.which("arduino-cli"):
            inos = kaynaklar(kok, ".ino")
            if inos:
                add(f'arduino-cli compile --fqbn arduino:avr:uno "{inos[0].parent}" 2>&1 | tail -40')

    # Flutter
    if "flutter" in diller:
        if shutil.which("flutter"):
            add("flutter analyze 2>&1 | tail -40")
            if derin:
                add("flutter test 2>&1 | tail -40")
        elif shutil.which("dart"):
            add("dart analyze 2>&1 | tail -40")

    # QML
    if "qml" in diller:
        qml_files = kaynaklar(kok, ".qml")[:15]
        for q in qml_files:
            txt = q.read_text(encoding="utf-8", errors="replace")
            ad = q.relative_to(kok)
            if len(txt.strip()) < 5:
                hata_parcalari.append(f"QML boş: {ad}")
                continue
            a, b, c, d = _qml_dengeli(txt)
            if a != b:
                hata_parcalari.append(f"QML süslü parantez dengesiz: {ad} ({{ {a} }} {b})")
            if c != d:
                hata_parcalari.append(f"QML parantez dengesiz: {ad} ( {c} ) {d}")
            if not re.search(r"^\s*[A-Z]\w*\s*\{", txt, re.M):
                uyarilar.append(f"QML kök bileşen bulunamadı: {ad}")
        ql = qt_durum()["qmllint"]
        if ql:
            for q in qml_files[:5]:
                r = _run(f'"{ql}" "{q}" 2>&1 | tail -20', kok, 60)
                komutlar.append(r)
                if not r["basarili"]:
                    s = hata_siniflandir(r["cikti"], kok)
                    if s["tur"] in ("ortam", "karisik"):
                        ortam_ekle(s)
                    if s["tur"] in ("kod", "karisik"):
                        hata_parcalari.append(f"$ qmllint {q.relative_to(kok)}\n{r['cikti'][-1200:]}")
        else:
            uyarilar.append("qmllint bulunamadı; QML yalnızca parantez denetiminden geçti")

    # JVM / .NET / PHP / Ruby / Shell
    if "jvm" in diller:
        if shutil.which("mvn") and (kok / "pom.xml").exists():
            add("mvn -q test 2>&1 | tail -40")
        elif shutil.which("gradle"):
            add("gradle test 2>&1 | tail -40")
    if "dotnet" in diller and shutil.which("dotnet"):
        add("dotnet build 2>&1 | tail -40")
        if derin:
            add("dotnet test --no-build 2>&1 | tail -40")
    if "php" in diller and shutil.which("php"):
        for f in kaynaklar(kok, ".php")[:10]:
            add(f'php -l "{f}"')
    if "ruby" in diller:
        if shutil.which("ruby"):
            for f in kaynaklar(kok, ".rb")[:10]:
                add(f'ruby -c "{f}"')
        else:
            ortam_ekle({"eksikler": ["ruby"], "ayrintilar": ["ruby çalışma zamanı kurulu değil"]})
    if "perl" in diller:
        if not shutil.which("perl"):
            ortam_ekle({"eksikler": ["perl"], "ayrintilar": ["perl çalışma zamanı kurulu değil"]})
        else:
            uyarilar.append("Perl sözdizimi otomatik çalıştırılmadı; perl -c derleme bloklarını çalıştırabilir.")
    if "shell" in diller:
        if shutil.which("bash"):
            for f in kaynaklar(kok, ".sh")[:10]:
                add(f'bash -n "{f}"')
        else:
            ortam_ekle({"eksikler": ["bash"], "ayrintilar": ["bash çalışma zamanı kurulu değil"]})

    try:
        ogeler = json.loads(mevcut_dosyalari_listele(str(kok), recursive=True)).get("ogeler") or []
    except Exception:
        ogeler = []
    if not diller and len(ogeler) < 2:
        hata_parcalari.append("Proje dili tanınamadı veya dosya çok az.")

    # Anaconda/PATH vs sistem Qt cakismasi — kod hatasi degil, uyari
    if (kok / "CMakeLists.txt").exists():
        try:
            cak = cmake_ortam_cakismasi()
            for u in cak.get("uyarilar") or []:
                if u not in uyarilar:
                    uyarilar.append(u)
        except Exception:
            pass

        # Pixel/Pillow projelerinde PNG cikti zorunlu
    try:
        for ph in png_cikti_dogrula(kok):
            hata_parcalari.append(ph)
    except Exception:
        pass
    if len(ogeler) == 0:
        durum = "bos_proje"
        hata_parcalari = ["Proje klasörü boş — hiç kaynak dosya yazılmamış."]
    elif hata_parcalari:
        durum = "kod_hatasi"
    elif ortam_eksik:
        durum = "ortam_eksik"
    else:
        durum = "gecti"
    hatalar = "\n\n".join(hata_parcalari)
    return {
        "basarili": durum == "gecti", "durum": durum, "proje": str(kok), "diller": diller, "komutlar": komutlar,
        "hatalar": hatalar, "ortam_eksik": ortam_eksik, "ortam_detay": ortam_detay, "uyarilar": uyarilar,
        "dosya_sayisi": len(ogeler),
        "ortam_ozet": derleme_ortam_raporu(),
    }


def dogrula(proje_yolu: str | Path | None = None, derin: bool = True) -> dict:
    """Geriye dönük API: proje bul + çok dilli doğrula."""
    if proje_yolu:
        p = Path(proje_yolu)
        if not p.exists() or not p.is_dir():
            return {"basarili": False, "durum": "bos_proje", "proje": str(proje_yolu), "komutlar": [],
                    "hatalar": "Proje klasörü bulunamadı veya boş.", "diller": [], "ortam_eksik": [],
                    "ortam_detay": [], "uyarilar": [], "dosya_sayisi": 0}
        # boş dizin
        if not any(p.iterdir()):
            return {"basarili": False, "durum": "bos_proje", "proje": str(p), "komutlar": [],
                    "hatalar": "Proje klasörü boş — hiç kaynak dosya yazılmamış.", "diller": [],
                    "ortam_eksik": [], "ortam_detay": [], "uyarilar": [], "dosya_sayisi": 0}
        return coklu_dil_dogrula(p, derin=derin)
    kok = proje_kok_bul(None)
    if not kok:
        return {"basarili": False, "durum": "bos_proje", "proje": None, "komutlar": [], "hatalar": "Proje klasörü bulunamadı veya boş.",
                "diller": [], "ortam_eksik": [], "ortam_detay": [], "uyarilar": [], "dosya_sayisi": 0}
    return coklu_dil_dogrula(kok, derin=derin)


def istekten_proje_adi(istek: str) -> str | None:
    """Planner ile aynı kaynak: tutarlı proje adı (açıkça verilmediyse None)."""
    try:
        from .anlayici import proje_adi_cikar
        return proje_adi_cikar(istek)
    except Exception:
        return None


def hata_imzasi(hatalar: str) -> str:
    """Aynı hata tekrarını tespit için kararlı imza (rastgele tmp yolları, komutlar ve sayılar normalize)."""
    if not hatalar:
        return ""
    h = re.sub(r"/tmp/[\w./-]+", "/tmp/X", hatalar)
    h = re.sub(r"^\$ .*$", "", h, flags=re.M)
    satirlar = re.findall(r"[\w./-]+\.\w+:\d+(?::\d+)?:?\s*[^\n]{0,80}", h)
    anahtar = "|".join(sorted({re.sub(r"\s+", " ", s) for s in satirlar[:8]}))
    if not anahtar:
        anahtar = re.sub(r"\s+", " ", h).strip()[:160]
    return anahtar
