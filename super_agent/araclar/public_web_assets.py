"""Bounded public-file downloads and authorized, robots-aware link inventories."""
from __future__ import annotations

import json
import os
import tempfile
import time
from collections import deque
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urldefrag, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests

from .. import config
from ..deep_research import _is_public_http_url
from ..registry import arac
from ..safe_http import get as safe_http_get

MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
MAX_CRAWL_PAGES = 100
MAX_CRAWL_PAGE_BYTES = 1024 * 1024
MAX_CRAWL_LINKS = 500
MAX_CRAWL_SECONDS = 300

_DOWNLOAD_TYPES = {
    ".pdf": {"application/pdf"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".gif": {"image/gif"},
    ".webp": {"image/webp"},
    ".mp3": {"audio/mpeg"},
    ".wav": {"audio/wav", "audio/x-wav"},
    ".ogg": {"audio/ogg", "application/ogg"},
    ".flac": {"audio/flac", "audio/x-flac"},
    ".m4a": {"audio/mp4", "audio/x-m4a"},
    ".aac": {"audio/aac", "audio/x-aac"},
    ".txt": {"text/plain"},
    ".csv": {"text/csv", "text/plain", "application/csv"},
}
_SENSITIVE_QUERY_KEYS = {"access_token", "apikey", "auth", "key", "password", "session", "token"}


class _LinkParser(HTMLParser):
    def __init__(self, limit: int = MAX_CRAWL_LINKS):
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.limit = limit

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a" and len(self.links) < self.limit:
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)


def _safe_https_url(url: str) -> bool:
    return urlsplit(url).scheme.lower() == "https" and _is_public_http_url(url)


def _workspace_path(path: str) -> Path:
    workspace = Path(config.WORKSPACE).expanduser().resolve()
    target = Path(path).expanduser()
    target = target if target.is_absolute() else workspace / target
    resolved = target.resolve()
    if workspace not in resolved.parents:
        raise ValueError(f"Output file must be inside the workspace: {workspace}")
    if target.is_symlink():
        raise ValueError("Output path cannot be a symbolic link.")
    return resolved


def _mime(response: requests.Response) -> str:
    return (response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()


def _read_limited(response: requests.Response, max_bytes: int) -> bytes:
    declared_length = response.headers.get("Content-Length")
    if declared_length and int(declared_length) > max_bytes:
        raise ValueError(f"Response exceeds the {max_bytes}-byte limit.")
    body = bytearray()
    for block in response.iter_content(32 * 1024):
        if not block:
            continue
        body.extend(block)
        if len(body) > max_bytes:
            raise ValueError(f"Response exceeds the {max_bytes}-byte limit.")
    return bytes(body)


def _file_signature_ok(extension: str, prefix: bytes) -> bool:
    signatures = {
        ".pdf": prefix.startswith(b"%PDF-"),
        ".png": prefix.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": prefix.startswith(b"\xff\xd8\xff"),
        ".jpeg": prefix.startswith(b"\xff\xd8\xff"),
        ".gif": prefix.startswith((b"GIF87a", b"GIF89a")),
        ".webp": len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP",
        ".mp3": prefix.startswith(b"ID3") or (
            len(prefix) >= 2 and prefix[0] == 0xFF and prefix[1] & 0xE0 == 0xE0
        ),
        ".wav": len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WAVE",
        ".ogg": prefix.startswith(b"OggS"),
        ".flac": prefix.startswith(b"fLaC"),
        ".m4a": len(prefix) >= 8 and prefix[4:8] == b"ftyp",
        ".aac": len(prefix) >= 2 and prefix[0] == 0xFF and prefix[1] & 0xF6 == 0xF0,
    }
    if extension in (".txt", ".csv"):
        if not prefix or b"\x00" in prefix:
            return False
        try:
            prefix.decode("utf-8-sig")
            return True
        except UnicodeDecodeError:
            return False
    return signatures.get(extension, False)


@arac(
    "İzinli/kullanıcının sağladığı HTTPS URL'sinden PDF, yaygın görsel/ses veya TXT/CSV indirir. "
    "Workspace dışına yazmaz, tür/imza/boyut doğrular ve dosyayı çalıştırmaz.",
    grup="web",
    anahtar=("indir", "download", "pdf", "mp3", "wav", "görsel dosyası"),
    parametreler={
        "url": "Kullanıcının verdiği veya açık indirme izni olan HTTPS URL",
        "dosya_yolu": "Workspace içindeki hedef dosya yolu; uzantı desteklenen türle eşleşmeli",
        "izinli": "Dosyanın indirilmesine/yasal kullanımına yetkiniz olduğunu açıkça onaylayın",
        "maks_bayt": "1 ile 52428800 (50 MiB) arasında üst sınır",
        "ustune_yaz": "Var olan hedef dosyanın üzerine yazmayı açıkça onayla",
    },
)
def izinli_dosya_indir(
    url: str,
    dosya_yolu: str,
    izinli: bool = False,
    maks_bayt: int = 20 * 1024 * 1024,
    ustune_yaz: bool = False,
) -> str:
    if not izinli:
        raise PermissionError("İndirme için URL ve kullanım/indirme izni açıkça doğrulanmalı.")
    max_bytes = int(maks_bayt)
    if not 1 <= max_bytes <= MAX_DOWNLOAD_BYTES:
        raise ValueError(f"maks_bayt 1 ile {MAX_DOWNLOAD_BYTES} arasında olmalı.")
    target = _workspace_path(dosya_yolu)
    extension = target.suffix.lower()
    if extension not in _DOWNLOAD_TYPES:
        raise ValueError(f"Desteklenmeyen dosya uzantısı: {extension or '(yok)'}")
    if target.exists() and not ustune_yaz:
        raise FileExistsError(f"Hedef zaten var; üstüne yazmak için ustune_yaz=true gerekli: {target}")
    current = url
    response = None
    for _ in range(4):
        if not _safe_https_url(current):
            raise ValueError("Yalnızca herkese açık HTTPS URL'leri indirilebilir.")
        response = safe_http_get(
            current,
            headers={"User-Agent": config.WEB_USER_AGENT},
            timeout=config.WEB_TIMEOUT,
            max_bytes=max_bytes,
            allow_redirects=False,
        )
        if response.is_redirect:
            location = response.headers.get("Location")
            response.close()
            if not location:
                raise ValueError("Redirect response had no Location header.")
            current = urljoin(current, location)
            continue
        break
    else:
        raise ValueError("Too many redirects.")
    if response is None:
        raise ValueError("No response.")

    temp_path = None
    prefix = bytearray()
    total = 0
    deadline = time.monotonic() + 300
    try:
        response.raise_for_status()
        content_type = _mime(response)
        if content_type not in _DOWNLOAD_TYPES[extension]:
            raise ValueError(f"Content-Type {content_type or '(missing)'} does not match {extension}.")
        declared_length = response.headers.get("Content-Length")
        if declared_length and int(declared_length) > max_bytes:
            raise ValueError("File exceeds the configured download size limit.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=f".{target.name}.", suffix=".part", dir=target.parent, delete=False,
        ) as temp:
            temp_path = Path(temp.name)
            for block in response.iter_content(64 * 1024):
                if not block:
                    continue
                if time.monotonic() >= deadline:
                    raise TimeoutError("Download exceeded the five-minute time limit.")
                total += len(block)
                if total > max_bytes:
                    raise ValueError("File exceeds the configured download size limit.")
                if len(prefix) < 32:
                    prefix.extend(block[:32 - len(prefix)])
                temp.write(block)
        if not total or not _file_signature_ok(extension, bytes(prefix)):
            raise ValueError("Downloaded bytes do not match the requested file format.")
        if target.exists() and not ustune_yaz:
            raise FileExistsError(f"Target appeared during download: {target}")
        os.replace(temp_path, target)
        temp_path = None
    finally:
        if response:
            response.close()
        if temp_path and temp_path.exists():
            temp_path.unlink()
    return json.dumps({
        "basarili": True,
        "dosya": str(target),
        "boyut_bayt": total,
        "icerik_turu": content_type,
        "kaynak_url": current,
        "calistirildi": False,
    }, ensure_ascii=False)


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    return parsed.scheme.lower(), (parsed.hostname or "").lower(), parsed.port or 443


def _public_link(url: str, base_origin: tuple[str, str, int]) -> str | None:
    candidate = urldefrag(url)[0]
    parsed = urlsplit(candidate)
    if parsed.scheme != "https" or not parsed.hostname or _origin(candidate) != base_origin:
        return None
    query_keys = {key.lower() for key, _ in parse_qsl(parsed.query)}
    if query_keys & _SENSITIVE_QUERY_KEYS or not _safe_https_url(candidate):
        return None
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))


@arac(
    "Yetkili HTTPS sitesindeki robots.txt izni olan aynı-origin HTML sayfalarının bağlantılarını "
    "yavaş ve sınırlı biçimde listeler; içerik, formlar, hesaplar veya kişisel kayıtlar çıkarmaz.",
    grup="web",
    anahtar=("site url tara", "url envanteri", "crawl site", "spider site", "site link audit"),
    parametreler={
        "baslangic_url": "Taranmasına yetkili olduğunuz sitenin HTTPS başlangıç URL'si",
        "yetkili": "Siteyi tarama yetkiniz olduğunu açıkça onaylayın",
        "maks_sayfa": "1 ile 100 arasında sayfa üst sınırı",
        "gecikme_sn": "Sayfalar arası en az 0.5 saniye",
    },
)
def site_url_listesi(
    baslangic_url: str,
    yetkili: bool = False,
    maks_sayfa: int = 30,
    gecikme_sn: float = 0.5,
) -> str:
    if not yetkili:
        raise PermissionError("Website link inventory requires explicit authorization.")
    max_pages = int(maks_sayfa)
    if not 1 <= max_pages <= MAX_CRAWL_PAGES:
        raise ValueError(f"maks_sayfa 1 ile {MAX_CRAWL_PAGES} arasında olmalı.")
    delay = max(0.5, min(float(gecikme_sn), 10.0))
    start = urldefrag(baslangic_url.strip())[0]
    if not _safe_https_url(start):
        raise ValueError("Crawler accepts only public HTTPS start URLs.")
    origin = _origin(start)
    origin_root = f"https://{origin[1]}" + (f":{origin[2]}" if origin[2] != 443 else "")
    robots_url = f"{origin_root}/robots.txt"
    if not _safe_https_url(robots_url):
        raise ValueError("Could not verify a public HTTPS robots.txt URL.")
    robots_response = safe_http_get(
        robots_url,
        headers={"User-Agent": config.WEB_USER_AGENT},
        timeout=config.WEB_TIMEOUT,
        max_bytes=128 * 1024,
        allow_redirects=False,
    )
    try:
        if robots_response.status_code in (401, 403):
            raise PermissionError("robots.txt denied access; crawl was not started.")
        if robots_response.status_code not in (200, 404, 410):
            raise RuntimeError(f"robots.txt could not be verified (HTTP {robots_response.status_code}).")
        robots_body = _read_limited(robots_response, 128 * 1024) if robots_response.status_code == 200 else b""
        robots_text = robots_body.decode(robots_response.encoding or "utf-8", errors="replace")
    finally:
        robots_response.close()
    parser = RobotFileParser()
    parser.set_url(robots_url)
    parser.parse(robots_text.splitlines())
    crawl_delay = parser.crawl_delay("SuperAgent") or parser.crawl_delay("*") or 0
    delay = max(delay, min(float(crawl_delay), 10.0))

    queue = deque([start])
    queued = {start}
    visited: list[str] = []
    found: list[str] = []
    errors: list[str] = []
    started = time.monotonic()
    while queue and len(visited) < max_pages and time.monotonic() - started < MAX_CRAWL_SECONDS:
        url = queue.popleft()
        if not parser.can_fetch("SuperAgent", url):
            continue
        try:
            if not _safe_https_url(url):
                continue
            response = safe_http_get(
                url,
                headers={"User-Agent": config.WEB_USER_AGENT},
                timeout=config.WEB_TIMEOUT,
                max_bytes=MAX_CRAWL_PAGE_BYTES,
                allow_redirects=False,
            )
            try:
                if response.is_redirect:
                    continue
                response.raise_for_status()
                content_type = _mime(response)
                if "text/html" not in content_type:
                    continue
                body = _read_limited(response, MAX_CRAWL_PAGE_BYTES)
                html = body.decode(response.encoding or "utf-8", errors="replace")
                final_url = response.url
            finally:
                response.close()
            if _origin(final_url) != origin:
                continue
            visited.append(url)
            link_parser = _LinkParser(MAX_CRAWL_LINKS - len(found))
            link_parser.feed(html)
            for href in link_parser.links:
                candidate = _public_link(urljoin(final_url, href), origin)
                if (
                    candidate and parser.can_fetch("SuperAgent", candidate)
                    and candidate not in queued and len(found) < MAX_CRAWL_LINKS
                ):
                    queued.add(candidate)
                    found.append(candidate)
                    queue.append(candidate)
            if queue and len(visited) < max_pages:
                time.sleep(delay)
        except (requests.RequestException, OSError, ValueError) as exc:
            errors.append(f"{url}: {str(exc)[:160]}")
    return json.dumps({
        "basarili": bool(visited),
        "baslangic_url": start,
        "sayfa_sayisi": len(visited),
        "url_sayisi": len(found),
        "url_listesi": found,
        "taranan_sayfalar": visited,
        "bekleyen_sayfa": len(queue),
        "robots_txt": robots_url,
        "gecikme_sn": delay,
        "sure_sn": round(time.monotonic() - started, 1),
        "hatalar": errors[:20],
    }, ensure_ascii=False)
