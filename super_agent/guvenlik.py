"""Komut ve yol güvenliği (tek yer, bağımlılıksız).

2.9.0:
- sudo/su/pkexec/doas agent tarafından çalıştırılamaz
- Her kabuk parçası (; && || | satır) AYRI denetlenir
- `rm -rf /tmp/x` meşru; `rm -fr ~`, `rm -rf $HOME` engellenir
- Agent kendi kaynak/hafıza dizinine yazamaz

2.10.0:
- Tek `&`, `$( )`, backtick, `<( )`, `xargs`, `find -exec/-delete`, `eval`, iç içe `bash -c`,
  heredoc içindeki komutlar da parçalanıp denetlenir.
- Meşru `cmd &` (arka plan) ve `$(pwd)` gibi zararsız alt komutlar yanlışlıkla engellenmez;
  tehlikeli çekirdek komut alt ifadede de yakalanır.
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
    """; && || | newline ve tek & ile ayır. Tırnak içi ayırıcılar korunmaz (şüphede parçala)."""
    # Önce tırnak dışındaki ayırıcıları kaba şekilde böl
    parcalar = []
    buf = []
    i, n = 0, len(komut)
    quote = None
    while i < n:
        c = komut[i]
        # ters eğik çizgiyle kaçırılmış ayraç: \; \& \| — ayraç sayma
        if c == "\\" and i + 1 < n:
            buf.append(c)
            buf.append(komut[i + 1])
            i += 2
            continue
        if quote:
            buf.append(c)
            if c == quote and (quote != '"' or (i > 0 and komut[i - 1] != "\\")):
                quote = None
            i += 1
            continue
        if c in ("'", '"'):
            quote = c
            buf.append(c)
            i += 1
            continue
        if c == "\n" or c == ";":
            parcalar.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        if c == "&" and (i + 1 >= n or komut[i + 1] != "&"):
            parcalar.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        if c == "&" and i + 1 < n and komut[i + 1] == "&":
            parcalar.append("".join(buf).strip())
            buf = []
            i += 2
            continue
        if c == "|" and i + 1 < n and komut[i + 1] == "|":
            parcalar.append("".join(buf).strip())
            buf = []
            i += 2
            continue
        if c == "|":
            parcalar.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(c)
        i += 1
    if buf:
        parcalar.append("".join(buf).strip())
    return [p for p in parcalar if p]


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


def _alt_komutlar(metin: str) -> list[str]:
    """$(...), `...`, <(...), process substitution ve heredoc gövdelerini çıkar."""
    bulunan = []
    for m in re.finditer(r"\$\(([^)]*)\)", metin):
        bulunan.append(m.group(1))
    for m in re.finditer(r"`([^`]*)`", metin):
        bulunan.append(m.group(1))
    for m in re.finditer(r"<\(([^)]*)\)", metin):
        bulunan.append(m.group(1))
    # heredoc: <<EOF ... EOF
    for m in re.finditer(r"<<[-]?\s*['\"]?(\w+)['\"]?\s*\n(.*?)\n\1\b", metin, re.S):
        bulunan.append(m.group(2))
    return bulunan


def komut_tehlikeli_mi(komut: str, _derinlik: int = 0) -> str | None:
    """Tehlikeliyse nedenini (str), değilse None döner."""
    if not komut or not komut.strip():
        return "boş komut"
    if _derinlik > 4:
        return "çok derin iç içe kabuk"
    k = komut.strip()
    if re.search(r":\s*\(\s*\)\s*\{.*\}\s*;\s*:", k):
        return "fork bomb"
    if re.search(r">\s*/dev/(sd|nvme|vd|hd|mmcblk)", k):
        return "doğrudan disk aygıtına yazma"
    if re.search(r"\b(curl|wget)\b[^|;]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", k):
        return "indirilen betiği doğrudan kabuğa verme (curl | sh)"
    # Alt komut / process substitution / heredoc içini de denetle
    if _derinlik < 4:
        for alt in _alt_komutlar(k):
            n = komut_tehlikeli_mi(alt, _derinlik + 1)
            if n:
                return f"alt komut: {n}"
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
        if ad == "eval":
            arg = " ".join(tok[1:])
            if arg:
                n = komut_tehlikeli_mi(arg, _derinlik + 1)
                if n:
                    return f"eval: {n}"
            else:
                return "eval kullanımı"
        if ad == "xargs":
            # xargs sonrası komut da denetlenmeli
            # xargs ... rm  → rm tehlikeli olabilir
            rest = tok[1:]
            # bayrakları atla
            j = 0
            while j < len(rest) and rest[j].startswith("-"):
                j += 1
            if j < len(rest):
                n = komut_tehlikeli_mi(" ".join(rest[j:]), _derinlik + 1)
                if n:
                    return f"xargs: {n}"
        if ad == "find":
            joined = " ".join(tok)
            # {} yer tutucusu: kapsam kullanıcı kontrolünde değil
            if "{}" in joined and re.search(r"-exec\b|-ok\b", joined):
                # -exec sonrası komutu ayrıca denetle
                if "-exec" in tok:
                    ix = tok.index("-exec")
                    n = komut_tehlikeli_mi(" ".join(tok[ix + 1:]).replace("{}", "/tmp/x"), _derinlik + 1)
                    if n:
                        return f"find -exec: {n}"
                # rm/chmod/chown/dd içeren -exec her zaman şüpheli
                if re.search(r"-exec\s+(rm|chmod|chown|dd|mkfs|sh|bash)\b", joined, re.I):
                    return "find -exec tehlikeli komut ({})"
            if re.search(r"-delete\b", joined):
                hedefler = [x for x in tok[1:] if not x.startswith("-") and x not in ("{}", ";", "+")]
                if not hedefler or any(
                    x in ("/", "/*", "~", "$HOME", ".") or x.startswith("/home") or x.startswith("/")
                    for x in hedefler
                ):
                    return "find -delete tehlikeli/geniş hedef"
    return None


# ---------------------------------------------------------------- yol güvenliği
_YAZMA_YASAK_ON = ("/etc", "/usr", "/bin", "/sbin", "/boot", "/dev", "/proc", "/sys", "/lib", "/lib64", "/var", "/root", "/run")
_GIZLI_DIZIN_ADLARI = {".ssh", ".aws", ".gnupg", ".azure", ".kube"}
_GIZLI_DOSYA_ADLARI = {
    ".bashrc", ".bash_profile", ".zshrc", ".profile", ".netrc", ".npmrc",
    ".pypirc", ".git-credentials", "credentials", "credentials.json",
    "secrets", "secrets.json", "secrets.yaml", "secrets.yml",
    "id_rsa", "id_ed25519", "id_ecdsa",
}
_GIZLI_DOSYA_EKLERI = (".pem", ".key", ".p12", ".pfx", ".token")


def _gizli_yol_mu(yol: Path) -> bool:
    ad = yol.name.lower()
    if (
        ad in _GIZLI_DOSYA_ADLARI
        or ad == ".env"
        or ad.startswith(".env.")
        or ad.endswith(_GIZLI_DOSYA_EKLERI)
    ):
        return True
    return any(
        parca.name.lower() in _GIZLI_DIZIN_ADLARI
        for parca in (yol, *yol.parents)
    )


def yol_coz(yol: str | os.PathLike) -> Path:
    p = Path(str(yol)).expanduser()
    if not p.is_absolute():
        kok = Path(os.getenv("SUPER_AGENT_WORKSPACE", str(config.PROJECT_ROOT))).expanduser()
        p = kok / p
    return p.resolve()


def yol_guvenli(yol: str | os.PathLike, yazma: bool = False) -> Path:
    """Yolu çözer; sırları ve workspace dışı yazmaları engeller. PermissionError fırlatır."""
    p = yol_coz(yol)
    s = str(p)
    if s == "/" or s == str(Path.home().resolve()):
        raise PermissionError(f"Güvenlik: bu yol engellendi: {p}")
    for on in _YAZMA_YASAK_ON:
        if (s == on or s.startswith(on + os.sep)) and not s.startswith("/var/tmp") and not s.startswith("/run/user"):
            if yazma or on in ("/etc", "/proc", "/sys", "/dev", "/boot", "/root"):
                raise PermissionError(f"Güvenlik: sistem yolu engellendi: {p}")
    home = Path.home().resolve()
    gizli_dizinler = (
        home / ".ssh", home / ".aws", home / ".gnupg", home / ".azure", home / ".kube",
        home / ".config" / "gcloud", home / ".config" / "gh", home / ".local" / "share" / "keyrings",
        home / ".mozilla" / "firefox", home / ".config" / "google-chrome",
        home / ".config" / "chromium",
    )
    if _gizli_yol_mu(p):
        raise PermissionError(f"Güvenlik: gizli bilgi dosyasına erişim engellendi: {p}")
    if any(p == gizli or gizli in p.parents for gizli in gizli_dizinler):
        raise PermissionError(f"Güvenlik: gizli bilgi dizinine erişim engellendi: {p}")
    if s.startswith("/proc/") and s.endswith("/environ"):
        raise PermissionError(f"Güvenlik: süreç ortamı okunamaz: {p}")
    if yazma:
        kok = Path(os.getenv("SUPER_AGENT_WORKSPACE", str(config.PROJECT_ROOT))).expanduser().resolve()
        try:
            p.relative_to(kok)
        except ValueError as e:
            raise PermissionError(f"Güvenlik: yazma yalnızca workspace içinde yapılabilir: {p}") from e
        korunan_adlar = {".git", "sessions", "runs", "eklentiler", "plugins"}
        if any(parca in korunan_adlar for parca in p.relative_to(kok).parts):
            raise PermissionError(f"Güvenlik: korunan workspace dizinine yazılamaz: {p}")
    if yazma and os.getenv("SUPER_AGENT_ALLOW_SELF_EDIT", "0") != "1":
        for korunan in (config.PROJECT_ROOT / "super_agent",):
            try:
                p.relative_to(korunan.resolve())
            except ValueError:
                continue
            raise PermissionError(f"Güvenlik: agent kendi kaynak dizinine yazamaz: {p} "
                                  "(izin için SUPER_AGENT_ALLOW_SELF_EDIT=1)")
    return p
