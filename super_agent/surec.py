"""Arka plan süreç yönetimi (2.11.0).

Uzun süren komutlar (uvicorn, airodump-ng, tcpdump, curl -N, ping …)
komut_calistir ile senkron çalıştırılmaz; surec_baslat ile arka planda başlatılır.
Kayıt sessions/surec_kayitlari.json'a yazılır; agent yeniden açılınca yetim süreçler bildirilir.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import signal
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import config

_SURECLER: dict[str, dict] = {}
_KILIT = threading.Lock()
_LOG_DIR = Path("sessions") / "surec_loglari"
_KAYIT_DOSYASI = Path("sessions") / "surec_kayitlari.json"

_MAX_SUREC = int(os.getenv("SUPER_AGENT_MAX_SUREC", "8"))

# Uzun süren / sunucu / akış komutları — komut_calistir bunları reddeder
_SUNUCU_KALIPLARI = re.compile(
    r"(?:"
    r"\buvicorn\b|\bgunicorn\b|\bhypercorn\b|"
    r"\bflask\s+run\b|\bflask\s+--app\b|"
    r"python[23]?\s+-m\s+(?:http\.server|uvicorn|flask|django)\b|"
    r"\bnpm\s+(?:start|run\s+dev|run\s+start|run\s+serve)\b|"
    r"\byarn\s+(?:start|dev|serve)\b|"
    r"\bpnpm\s+(?:start|dev|serve)\b|"
    r"\bnode\s+[^\s]*(?:server|app|index)\.js\b|"
    r"--reload\b|\brunserver\b|"
    r"\bdjango-admin\s+runserver\b|\bmanage\.py\s+runserver\b|"
    r"\bnext\s+(?:dev|start)\b|\bvite\b|\bwebpack-dev-server\b|"
    # 2.11: streaming / sürekli izleme
    r"\bcurl\b[^\n]*?(?:--no-buffer|\s-N\b|\s--no-buffer\b)|"
    r"\btail\s+-f\b|\btail\s+--follow\b|"
    r"\btcpdump\b|\bairodump-ng\b|\baireplay-ng\b|\bairmon-ng\b|"
    r"\btshark\b|\bwireshark\b|"
    r"\bping\b(?!\s+-[cC]\s+\d)|\bnmap\b[^\n]*?-s[nN]|"
    r"\bjournalctl\s+-f\b|\bwatch\s+"
    r")",
    re.I,
)


def sunucu_komutu_mu(komut: str) -> bool:
    if not komut or not str(komut).strip():
        return False
    return bool(_SUNUCU_KALIPLARI.search(komut))


def _json(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False)


def _bos_port_bul(baslangic: int = 8000, deneme: int = 40) -> int:
    for p in range(baslangic, baslangic + deneme):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return baslangic


def _port_acik_mi(port: int, host: str = "127.0.0.1", zaman_asimi: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=zaman_asimi):
            return True
    except OSError:
        return False


def _log_oku(yol: Path, son_n: int = 80) -> str:
    try:
        if not yol.exists():
            return ""
        with open(yol, "r", encoding="utf-8", errors="replace") as f:
            satirlar = f.readlines()
        return "".join(satirlar[-son_n:])
    except Exception:
        return ""


def _pid_canli(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # var ama erişemiyoruz
    except Exception:
        return Path(f"/proc/{pid}").exists()


def _process_start_token(pid: int) -> str | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        fields = stat[stat.rfind(")") + 2:].split()
        return fields[19]
    except (OSError, IndexError):
        return None


def _kayitli_surec_ayni_mi(record: dict) -> bool:
    pid = int(record.get("pid") or 0)
    expected = record.get("process_start_token")
    if not pid or not expected or _process_start_token(pid) != expected:
        return False
    try:
        return os.getpgid(pid) == pid
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _kayit_yaz() -> None:
    """Bellekteki süreçleri (proc nesnesi hariç) diske yaz."""
    with _KILIT:
        veri = []
        for k in _SURECLER.values():
            veri.append({
                "id": k["id"],
                "pid": k["pid"],
                "komut": k["komut"],
                "cwd": k["cwd"],
                "log": k["log"],
                "baslangic": k["baslangic"],
                "process_start_token": k.get("process_start_token"),
                "port": k.get("port"),
                "etkilesimli": bool(k.get("etkilesimli")),
            })
    try:
        _KAYIT_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        _KAYIT_DOSYASI.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def onceki_oturum_sureclerini_yukle() -> list[dict]:
    """Agent başlangıcında: kayıt dosyasını oku, canlı pid'leri bildir, ölüleri sil."""
    if not _KAYIT_DOSYASI.exists():
        return []
    try:
        veri = json.loads(_KAYIT_DOSYASI.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(veri, list):
        return []
    canlilar, oluler = [], []
    for k in veri:
        pid = k.get("pid")
        if pid and _kayitli_surec_ayni_mi(k):
            canlilar.append(k)
            # Belleğe geri yükle (proc yok; log/durum okunabilir, durdur killpg ile)
            sid = k.get("id") or uuid.uuid4().hex[:12]
            with _KILIT:
                if sid not in _SURECLER:
                    _SURECLER[sid] = {
                        "id": sid,
                        "pid": int(pid),
                        "komut": k.get("komut", ""),
                        "cwd": k.get("cwd", ""),
                        "log": k.get("log", ""),
                        "baslangic": k.get("baslangic") or time.time(),
                        "process_start_token": k.get("process_start_token"),
                        "proc": None,  # yabancı süreç
                        "log_f": None,
                        "port": k.get("port"),
                        "etkilesimli": bool(k.get("etkilesimli")),
                        "yetim": True,
                    }
        else:
            oluler.append(k)
    if canlilar or oluler:
        _kayit_yaz()
    return canlilar


def surec_baslat(
    komut: str,
    cwd: str = "",
    hazir_port: int = 0,
    hazir_regex: str = "",
    hazir_zaman_asimi: int = 30,
    hazir_mod: str = "",
    etkilesimli: bool = False,
) -> str:
    """Arka planda süreç başlatır.

    hazir_mod:
      - "port": hazir_port açılana kadar bekle
      - "regex": hazir_regex log'da görünene kadar bekle
      - "hemen": ~0.4sn canlılık kontrolü, sonra hemen dön (hazir=null)
      - "" (boş): port verilmişse port, regex verilmişse regex, ikisi de yoksa hemen
    """
    if not komut or not str(komut).strip():
        return _json({"hata": "komut boş"})
    from .guvenlik import komut_tehlikeli_mi
    neden = komut_tehlikeli_mi(komut)
    if neden:
        return _json({"hata": f"Güvenlik: {neden}", "engellendi": True})

    with _KILIT:
        calisan = sum(1 for k in _SURECLER.values() if k.get("proc") is None or k["proc"].poll() is None)
    if calisan >= _MAX_SUREC:
        return _json({
            "hata": f"Eşzamanlı süreç üst sınırı aşıldı (SUPER_AGENT_MAX_SUREC={_MAX_SUREC}). "
                    "Önce surec_durdur ile yer aç.",
            "limit": _MAX_SUREC,
            "calisan": calisan,
        })

    cwd_path = Path(cwd).resolve() if cwd else Path(config.PROJECT_ROOT).resolve()
    if not cwd_path.is_dir():
        return _json({"hata": f"cwd bulunamadı: {cwd_path}"})

    # hazir_mod çözümle
    mod = (hazir_mod or "").strip().lower()
    if not mod:
        if hazir_port:
            mod = "port"
        elif hazir_regex:
            mod = "regex"
        else:
            mod = "hemen"
    if mod not in ("port", "regex", "hemen"):
        return _json({"hata": f"geçersiz hazir_mod: {hazir_mod} (port|regex|hemen)"})

    sid = uuid.uuid4().hex[:12]
    log_yolu = _LOG_DIR / f"{sid}.log"

    stdin_hedef = subprocess.PIPE if etkilesimli else subprocess.DEVNULL
    try:
        from .sandbox import apply_resource_limits, sandbox_command

        log_yolu.parent.mkdir(parents=True, exist_ok=True)
        sandboxed, env = sandbox_command(["/bin/bash", "-o", "pipefail", "-c", komut], cwd_path)
        log_f = open(log_yolu, "w", encoding="utf-8", buffering=1)
        proc = subprocess.Popen(
            sandboxed,
            stdin=stdin_hedef,
            stdout=log_f,
            stderr=subprocess.STDOUT,
            cwd=str(cwd_path),
            env=env,
            start_new_session=True,
            text=True if etkilesimli else False,
            preexec_fn=apply_resource_limits,
        )
    except Exception as e:
        return _json({"hata": str(e)})

    kayit = {
        "id": sid,
        "pid": proc.pid,
        "komut": komut,
        "cwd": str(cwd_path),
        "log": str(log_yolu),
        "baslangic": time.time(),
        "process_start_token": _process_start_token(proc.pid),
        "proc": proc,
        "log_f": log_f,
        "port": int(hazir_port) if hazir_port else None,
        "etkilesimli": bool(etkilesimli),
        "yetim": False,
    }
    with _KILIT:
        _SURECLER[sid] = kayit
    _kayit_yaz()

    # --- hemen modu: kısa canlılık kontrolü ---
    if mod == "hemen":
        time.sleep(0.4)
        rc = proc.poll()
        if rc is not None:
            log_son = _log_oku(log_yolu, 40)
            with _KILIT:
                _SURECLER.pop(sid, None)
            try:
                log_f.close()
            except Exception:
                pass
            _kayit_yaz()
            sonuc = {
                "basarili": rc == 0,
                "cikis_kodu": rc,
                "log_sonu": log_son,
                "komut": komut,
            }
            if rc == 0:
                sonuc["bilgi"] = "Süreç başarıyla tamamlandı."
            else:
                sonuc["hata"] = f"Süreç hemen sonlandı (çıkış={rc})"
            return _json(sonuc)
        return _json({
            "surec_id": sid,
            "pid": proc.pid,
            "hazir": None,
            "bilgi": "Hazır sinyali yok; süreç arka planda çalışıyor (hazir_mod=hemen)",
            "log": str(log_yolu),
            "komut": komut,
            "etkilesimli": bool(etkilesimli),
        })

    # port / regex bekleme
    timeout = max(1, min(int(hazir_zaman_asimi or 30), 180))
    deadline = time.time() + timeout
    regex = re.compile(hazir_regex, re.I) if hazir_regex else None
    port = int(hazir_port) if hazir_port else 0

    while time.time() < deadline:
        rc = proc.poll()
        if rc is not None:
            log_son = _log_oku(log_yolu, 40)
            with _KILIT:
                _SURECLER.pop(sid, None)
            try:
                log_f.close()
            except Exception:
                pass
            _kayit_yaz()
            return _json({
                "hata": f"Süreç hemen sonlandı (çıkış={rc})",
                "cikis_kodu": rc,
                "log_sonu": log_son,
                "komut": komut,
                "ipucu": "Port çakışması olabilir; boş port: " + str(_bos_port_bul()),
            })
        if mod == "port" and port and _port_acik_mi(port):
            return _json({
                "surec_id": sid, "pid": proc.pid, "hazir": True, "port": port,
                "log": str(log_yolu), "komut": komut, "etkilesimli": bool(etkilesimli),
            })
        if mod == "regex" and regex:
            log_son = _log_oku(log_yolu, 30)
            if regex.search(log_son):
                return _json({
                    "surec_id": sid, "pid": proc.pid, "hazir": True,
                    "log": str(log_yolu), "komut": komut, "etkilesimli": bool(etkilesimli),
                })
        time.sleep(0.3)

    rc = proc.poll()
    log_son = _log_oku(log_yolu, 50)
    if rc is not None:
        with _KILIT:
            _SURECLER.pop(sid, None)
        try:
            log_f.close()
        except Exception:
            pass
        _kayit_yaz()
        return _json({
            "hata": f"Hazır olmadan süreç bitti (çıkış={rc})",
            "cikis_kodu": rc, "log_sonu": log_son, "komut": komut,
        })
    return _json({
        "surec_id": sid, "pid": proc.pid, "hazir": False,
        "uyari": f"{timeout}sn içinde hazır sinyali gelmedi; süreç çalışıyor olabilir",
        "log_sonu": log_son, "log": str(log_yolu), "komut": komut,
        "bos_port_onerisi": _bos_port_bul(),
    })


def surec_log(surec_id: str, son_n: int = 80) -> str:
    with _KILIT:
        k = _SURECLER.get(surec_id)
    if not k:
        return _json({"hata": f"süreç bulunamadı: {surec_id}"})
    calisiyor = False
    if k.get("proc") is not None:
        calisiyor = k["proc"].poll() is None
    else:
        calisiyor = _kayitli_surec_ayni_mi(k)
    return _json({
        "surec_id": surec_id,
        "log": _log_oku(Path(k["log"]), int(son_n or 80)),
        "pid": k.get("pid"),
        "calisiyor": calisiyor,
    })


def surec_durum(surec_id: str = "") -> str:
    with _KILIT:
        if surec_id:
            k = _SURECLER.get(surec_id)
            if not k:
                return _json({"hata": f"süreç bulunamadı: {surec_id}"})
            liste = [k]
        else:
            liste = list(_SURECLER.values())
    sonuc = []
    for k in liste:
        if k.get("proc") is not None:
            rc = k["proc"].poll()
            calisiyor = rc is None
        else:
            calisiyor = _kayitli_surec_ayni_mi(k)
            rc = None if calisiyor else -1
        sonuc.append({
            "surec_id": k["id"],
            "pid": k["pid"],
            "komut": (k["komut"] or "")[:120],
            "cwd": k["cwd"],
            "calisiyor": calisiyor,
            "cikis_kodu": rc,
            "sure_sn": round(time.time() - k["baslangic"], 1),
            "port": k.get("port"),
            "etkilesimli": bool(k.get("etkilesimli")),
            "yetim": bool(k.get("yetim")),
        })
    return _json({"surecler": sonuc, "adet": len(sonuc)})


def surec_durdur(surec_id: str) -> str:
    with _KILIT:
        k = _SURECLER.pop(surec_id, None)
    if not k:
        return _json({"hata": f"süreç bulunamadı: {surec_id}"})
    proc = k.get("proc")
    pid = k["pid"]
    if proc is None and not _kayitli_surec_ayni_mi(k):
        _kayit_yaz()
        return _json({
            "hata": "Kayıtlı PID artık aynı süreç değil veya kimliği doğrulanamadı; hiçbir süreç durdurulmadı.",
            "surec_id": surec_id,
            "durduruldu": False,
        })
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except Exception:
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        else:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
    deadline = time.time() + 4
    while time.time() < deadline:
        if proc is not None:
            if proc.poll() is not None:
                break
        elif not _pid_canli(pid):
            break
        time.sleep(0.2)
    if (proc is not None and proc.poll() is None) or (proc is None and _pid_canli(pid)):
        try:
            os.killpg(pid, signal.SIGKILL)
        except Exception:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                if proc is not None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        if proc is not None:
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
    if k.get("log_f"):
        try:
            k["log_f"].close()
        except Exception:
            pass
    _kayit_yaz()
    cikis = proc.poll() if proc is not None else None
    return _json({
        "surec_id": surec_id,
        "durduruldu": True,
        "cikis_kodu": cikis,
        "log_sonu": _log_oku(Path(k["log"]), 30) if k.get("log") else "",
    })


def surec_girdi_gonder(surec_id: str, metin: str, yeni_satir: bool = True) -> str:
    """Etkileşimli başlatılmış sürece stdin üzerinden metin gönder."""
    with _KILIT:
        k = _SURECLER.get(surec_id)
    if not k:
        return _json({"hata": f"süreç bulunamadı: {surec_id}"})
    if not k.get("etkilesimli"):
        return _json({
            "hata": "Bu süreç etkileşimli başlatılmadı (etkilesimli=False). "
                    "Girdi göndermek için surec_baslat(..., etkilesimli=True) kullan.",
            "surec_id": surec_id,
        })
    proc = k.get("proc")
    if proc is None:
        return _json({"hata": "Yetim süreç; stdin erişimi yok (önceki oturumdan kalan pid)", "surec_id": surec_id})
    if proc.stdin is None:
        return _json({"hata": "stdin PIPE değil", "surec_id": surec_id})
    if proc.poll() is not None:
        return _json({"hata": "süreç artık çalışmıyor", "cikis_kodu": proc.poll()})
    data = str(metin or "")
    if yeni_satir and not data.endswith("\n"):
        data += "\n"
    try:
        proc.stdin.write(data)
        proc.stdin.flush()
    except Exception as e:
        return _json({"hata": f"stdin yazma: {e}", "surec_id": surec_id})
    return _json({"surec_id": surec_id, "gonderildi": True, "bayt": len(data.encode("utf-8", errors="replace"))})


def tum_surecleri_temizle() -> int:
    with _KILIT:
        ids = list(_SURECLER.keys())
    n = 0
    for sid in ids:
        try:
            surec_durdur(sid)
            n += 1
        except Exception:
            pass
    return n


def calisan_surec_ozeti(maks: int = 12) -> str:
    """Executor adım context'i için kısa metin."""
    try:
        d = json.loads(surec_durum())
    except Exception:
        return ""
    liste = d.get("surecler") or []
    if not liste:
        return ""
    satirlar = []
    for s in liste[:maks]:
        if not s.get("calisiyor"):
            continue
        satirlar.append(
            f"- id={s.get('surec_id')} pid={s.get('pid')} port={s.get('port')} "
            f"sure={s.get('sure_sn')}sn komut={s.get('komut', '')[:80]}"
        )
    if not satirlar:
        return ""
    return "Çalışan arka plan süreçleri:\n" + "\n".join(satirlar)


def http_istek_stdlib(
    url: str,
    method: str = "GET",
    json_veri: str = "",
    headers: str = "",
    zaman_asimi: float = 10,
    yeniden_deneme: int = 3,
) -> str:
    import urllib.error
    import urllib.request

    method = (method or "GET").upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        return _json({"hata": f"Geçersiz metot: {method}"})

    basliklar = {"User-Agent": getattr(config, "WEB_USER_AGENT", "SuperAgent/2.11")}
    if headers:
        try:
            h = json.loads(headers) if isinstance(headers, str) else headers
            if isinstance(h, dict):
                basliklar.update({str(k): str(v) for k, v in h.items()})
        except Exception:
            pass

    body = None
    if json_veri:
        try:
            json.loads(json_veri) if isinstance(json_veri, str) else json_veri
            body = (json_veri if isinstance(json_veri, str) else json.dumps(json_veri)).encode("utf-8")
            basliklar.setdefault("Content-Type", "application/json")
        except Exception:
            body = str(json_veri).encode("utf-8")

    son_hata = None
    deneme = max(1, min(int(yeniden_deneme or 1), 8))
    for i in range(deneme):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=body, headers=basliklar, method=method)
            with urllib.request.urlopen(req, timeout=float(zaman_asimi or 10)) as resp:
                ham = resp.read(500_000)
                metin = ham.decode("utf-8", errors="replace")
                return _json({
                    "durum_kodu": resp.status, "url": url,
                    "sure_ms": int((time.time() - t0) * 1000),
                    "govde": metin[:8000], "basarili": 200 <= resp.status < 400,
                })
        except urllib.error.HTTPError as e:
            try:
                govde = e.read(4000).decode("utf-8", errors="replace")
            except Exception:
                govde = ""
            return _json({
                "durum_kodu": e.code, "url": url,
                "sure_ms": int((time.time() - t0) * 1000),
                "govde": govde, "basarili": False, "hata": str(e),
            })
        except Exception as e:
            son_hata = str(e)
            if i + 1 < deneme:
                time.sleep(0.4 * (i + 1))
                continue
            return _json({"hata": son_hata, "url": url, "basarili": False, "deneme": deneme})
    return _json({"hata": son_hata or "bilinmeyen", "basarili": False})


atexit.register(tum_surecleri_temizle)
