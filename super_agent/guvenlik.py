"""Komut ve yol güvenliği (tek yer, bağımlılıksız).

2.9.0:
- sudo/su/pkexec/doas agent tarafından çalıştırılamaz (log'da parola istemi ve `sudo kill -9` görüldü)
- Her kabuk parçası (; && || | satır) AYRI denetlenir (eski sürümde izinli bir önek tüm listeyi atlatıyordu)
- `rm -rf /tmp/x` gibi meşru komutlar artık yanlışlıkla engellenmez; `rm -fr ~`, `rm -rf $HOME` artık engellenir
- Agent kendi kaynak kodunu (super_agent/) ve hafızasını (sessions/) yazma araçlarıyla bozamaz
"""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

from . import config

_SISTEM_DIZINLERI = {"bin", "boot", "dev", "etc", "home", "lib", "lib32", "lib64", "opt", "proc", "root", "run",
                     "sbin", "srv", "sys", "usr", "var"}
_YETKI = {"sudo", "su", "pkexec", "doas"}
_PAKET_YONETICILERI = {"apt", "apt-get", "dnf", "yum", "pacman", "zypper", "snap", "flatpak", "brew"}
_SARMALAYICI = {"env", "nohup", "time", "nice", "ionice", "command", "exec", "timeout", "stdbuf", "setsid"}


def _kabuk_parcalari(komut: str) -> list[str]:
    return [p.strip() for p in re.split(r"\|\||&&|[;|\n]", komut) if p.strip()]


def _tokenlar(parca: str) -> list[str]:
    try:
        return shlex.split(parca, posix=True)
    except ValueError:
        return parca.split()


def _sarmalayicilari_soy(tok: list[str]) -> list[str]:
    i = 0
    while i < len(tok):
        t = tok[i]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", t):
            i += 1
        elif t in _SARMALAYICI:
            i += 1
            # timeout 30 cmd / nice -n 5 cmd: sayısal ve -x argümanlarını atla
            while i < len(tok) and (tok[i].startswith("-") or re.fullmatch(r"\d+[smhd]?", tok[i])):
                i += 1
        else:
            break
    return tok[i:]


def _rm_tehlikeli(tok: list[str]) -> str | None:
    bayraklar = [t for t in tok[1:] if t.startswith("-")]
    ozyinelemeli = any(("r" in b.lower() and not b.startswith("--")) or b == "--recursive" for b in bayraklar)
    if not ozyinelemeli:
        return None
    hedefler = [t for t in tok[1:] if not t.startswith("-")]
    home = os.path.expanduser("~")
    for h in hedefler:
        hx = h.replace("$HOME", home).replace("${HOME}", home)
        hx = os.path.expanduser(hx)
        norm = hx.rstrip("/") or "/"
        if norm in ("/", "*", ".", "..", home) or hx in ("/*", "~", "~/") or norm == home.rstrip("/"):
            return f"rm -r hedefi çok geniş: {h}"
        if norm.startswith("/"):
            parcalar = [p for p in norm.split("/") if p]
            if len(parcalar) <= 1 and parcalar and parcalar[0] in _SISTEM_DIZINLERI:
                return f"sistem dizini silinemez: {h}"
            if len(parcalar) == 2 and parcalar[0] == "home":
                return f"ev dizini silinemez: {h}"
    return None


def komut_tehlikeli_mi(komut: str, _derinlik: int = 0) -> str | None:
    """Tehlikeliyse nedenini (str), değilse None döner."""
    if not komut or not komut.strip():
        return "boş komut"
    k = komut.strip()
    if re.search(r":\s*\(\s*\)\s*\{.*\}\s*;\s*:", k):
        return "fork bomb"
    if re.search(r">\s*/dev/(sd|nvme|vd|hd|mmcblk)", k):
        return "doğrudan disk aygıtına yazma"
    if re.search(r"\b(curl|wget)\b[^|;]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", k):
        return "indirilen betiği doğrudan kabuğa verme (curl | sh)"
    for parca in _kabuk_parcalari(k):
        tok = _sarmalayicilari_soy(_tokenlar(parca))
        if not tok:
            continue
        ad = os.path.basename(tok[0])
        if ad in _YETKI and not config.ALLOW_SUDO:
            return (f"'{ad}' agent tarafından çalıştırılmaz (parola ister, sistemi değiştirir). "
                    "Gerekli komutu kullanıcıya öner; kendin çalıştırma.")
        if ad in _PAKET_YONETICILERI and re.search(r"\b(install|remove|purge|upgrade|update|-S|-R)\b", parca):
            return f"sistem paketi kurulumu/kaldırma agent tarafından yapılmaz ({ad}); kurulum komutunu kullanıcıya öner"
        if ad == "rm":
            neden = _rm_tehlikeli(tok)
            if neden:
                return neden
        if ad.startswith("mkfs") or ad in ("fdisk", "parted", "wipefs", "sfdisk", "cfdisk"):
            return f"disk biçimlendirme/bölümleme: {ad}"
        if ad == "dd" and any(t.startswith("of=/dev/") for t in tok[1:]):
            return "dd ile aygıta yazma"
        if ad in ("shutdown", "reboot", "halt", "poweroff"):
            return f"sistem kapatma/yeniden başlatma: {ad}"
        if ad == "init" and len(tok) > 1 and tok[1] in ("0", "6"):
            return "init 0/6"
        if ad == "systemctl" and any(t in ("poweroff", "reboot", "halt", "kexec") for t in tok[1:]):
            return "systemctl ile kapatma/yeniden başlatma"
        if ad in ("killall", "pkill"):
            return f"{ad} agent tarafından kullanılmaz (Ollama dahil kullanıcı süreçlerini öldürebilir)"
        if ad == "kill" and any(t in ("-1", "-9") for t in tok[1:]) and "-1" in tok[1:]:
            return "kill -1 (tüm süreçler)"
        if ad in ("chmod", "chown") and any(t in ("-R", "-r", "--recursive") for t in tok[1:]) and any(t in ("/", "/*") for t in tok[1:]):
            return f"{ad} -R /"
        if ad in ("bash", "sh", "zsh") and "-c" in tok and _derinlik < 3:
            i = tok.index("-c")
            if i + 1 < len(tok):
                n = komut_tehlikeli_mi(tok[i + 1], _derinlik + 1)
                if n:
                    return n
    return None


# ---------------------------------------------------------------- yol güvenliği
_YAZMA_YASAK_ON = ("/etc", "/usr", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys", "/lib", "/lib64", "/var", "/root", "/run")


def yol_coz(yol: str | os.PathLike) -> Path:
    p = Path(str(yol)).expanduser()
    if not p.is_absolute():
        p = config.PROJECT_ROOT / p
    return p.resolve()


def yol_guvenli(yol: str | os.PathLike, yazma: bool = False) -> Path:
    """Yolu çözer; sistem dizinlerini ve (yazma için) agent'ın kendi dosyalarını engeller. PermissionError fırlatır."""
    p = yol_coz(yol)
    s = str(p)
    if s == "/" or s == str(Path.home().resolve()):
        raise PermissionError(f"Güvenlik: bu yol engellendi: {p}")
    for on in _YAZMA_YASAK_ON:
        if (s == on or s.startswith(on + os.sep)) and not s.startswith("/var/tmp") and not s.startswith("/run/user"):
            if yazma or on in ("/etc", "/proc", "/sys", "/dev", "/boot", "/root"):
                raise PermissionError(f"Güvenlik: sistem yolu engellendi: {p}")
    if yazma and os.getenv("SUPER_AGENT_ALLOW_SELF_EDIT", "0") != "1":
        for korunan in (config.PROJECT_ROOT / "super_agent", config.PROJECT_ROOT / "sessions"):
            try:
                p.relative_to(korunan.resolve())
            except ValueError:
                continue
            raise PermissionError(f"Güvenlik: agent kendi kaynak/hafıza dizinine yazamaz: {p} "
                                  "(izin için SUPER_AGENT_ALLOW_SELF_EDIT=1)")
    return p
