import json
from unittest.mock import patch

import pytest
import requests

from super_agent import config
from super_agent.araclar import public_web_assets as web_assets


class FakeResponse:
    def __init__(self, url, body=b"", content_type="text/plain", status=200, headers=None):
        self.url = url
        self.status_code = status
        self.headers = {"Content-Type": content_type, **(headers or {})}
        self.encoding = "utf-8"
        self.is_redirect = status in (301, 302, 303, 307, 308)
        self._body = body
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size):
        for offset in range(0, len(self._body), chunk_size):
            yield self._body[offset:offset + chunk_size]

    def close(self):
        self.closed = True


def test_download_requires_explicit_permission_and_never_fetches_without_it():
    with patch.object(web_assets, "safe_http_get") as get:
        with pytest.raises(PermissionError):
            web_assets.izinli_dosya_indir(
                "https://files.example.org/guide.pdf", "downloads/guide.pdf",
            )
    get.assert_not_called()


def test_download_validates_https_type_signature_scope_and_does_not_execute(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(config, "WORKSPACE", workspace)
    monkeypatch.setattr(web_assets, "_is_public_http_url", lambda url: True)
    response = FakeResponse(
        "https://files.example.org/guide.pdf",
        b"%PDF-1.7\nexample document",
        "application/pdf",
    )
    with patch.object(web_assets, "safe_http_get", return_value=response):
        result = json.loads(web_assets.izinli_dosya_indir(
            "https://files.example.org/guide.pdf",
            "downloads/guide.pdf",
            izinli=True,
        ))
    saved = workspace / "downloads" / "guide.pdf"
    assert result["basarili"]
    assert result["calistirildi"] is False
    assert saved.read_bytes().startswith(b"%PDF-")
    assert response.closed


def test_download_rejects_mime_mismatch_size_overflow_and_private_destinations(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr(config, "WORKSPACE", workspace)
    monkeypatch.setattr(web_assets, "_is_public_http_url", lambda url: True)
    wrong_type = FakeResponse("https://files.example.org/image.png", b"%PDF-1.7", "application/pdf")
    with patch.object(web_assets, "safe_http_get", return_value=wrong_type):
        with pytest.raises(ValueError, match="Content-Type"):
            web_assets.izinli_dosya_indir(
                "https://files.example.org/image.png", "out/image.png", izinli=True,
            )
    too_large = FakeResponse("https://files.example.org/a.pdf", b"%PDF-" + b"x" * 20, "application/pdf")
    with patch.object(web_assets, "safe_http_get", return_value=too_large):
        with pytest.raises(ValueError, match="size limit"):
            web_assets.izinli_dosya_indir(
                "https://files.example.org/a.pdf", "out/a.pdf", izinli=True, maks_bayt=10,
            )
    monkeypatch.setattr(web_assets, "_is_public_http_url", lambda url: False)
    with patch.object(web_assets, "safe_http_get") as get:
        with pytest.raises(ValueError, match="HTTPS"):
            web_assets.izinli_dosya_indir(
                "https://127.0.0.1/a.pdf", "out/a.pdf", izinli=True,
            )
    get.assert_not_called()


def test_download_rejects_workspace_escape_and_overwrite_by_default(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    existing = workspace / "existing.pdf"
    existing.write_bytes(b"%PDF-1.7")
    outside = tmp_path / "outside.pdf"
    monkeypatch.setattr(config, "WORKSPACE", workspace)
    with pytest.raises(ValueError, match="inside the workspace"):
        web_assets._workspace_path(str(outside))
    with pytest.raises(FileExistsError, match="ustune_yaz"):
        web_assets.izinli_dosya_indir(
            "https://files.example.org/existing.pdf",
            "existing.pdf",
            izinli=True,
        )


def test_site_inventory_requires_authorization_and_honors_robots_same_origin():
    with patch.object(web_assets, "safe_http_get") as get:
        with pytest.raises(PermissionError):
            web_assets.site_url_listesi("https://site.example.org/", yetkili=False)
    get.assert_not_called()

    robots = FakeResponse(
        "https://site.example.org/robots.txt",
        b"User-agent: *\nAllow: /\nDisallow: /private\n",
    )
    home = FakeResponse(
        "https://site.example.org/",
        b'<a href="/page">page</a><a href="/private">private</a>'
        b'<a href="https://elsewhere.example/x">external</a>'
        b'<a href="/download?access_token=secret">secret</a>',
        "text/html",
    )
    page = FakeResponse(
        "https://site.example.org/page",
        b'<a href="/next">next</a>',
        "text/html",
    )
    monkeypatcher = patch.object(web_assets, "_is_public_http_url", lambda url: True)
    with monkeypatcher, patch.object(web_assets, "safe_http_get", side_effect=[robots, home, page]), \
            patch.object(web_assets.time, "sleep"):
        result = json.loads(web_assets.site_url_listesi(
            "https://site.example.org/", yetkili=True, maks_sayfa=2,
        ))
    assert result["sayfa_sayisi"] == 2
    assert result["url_listesi"] == ["https://site.example.org/page", "https://site.example.org/next"]
    assert all("secret" not in url and "elsewhere" not in url for url in result["url_listesi"])
    assert robots.closed and home.closed and page.closed


def test_site_inventory_validates_limits_and_blocks_private_or_http_targets():
    with pytest.raises(ValueError, match="1 ile 100"):
        web_assets.site_url_listesi("https://site.example.org", yetkili=True, maks_sayfa=101)
    with patch.object(web_assets, "_is_public_http_url", return_value=False), \
            patch.object(web_assets, "safe_http_get") as get:
        with pytest.raises(ValueError, match="public HTTPS"):
            web_assets.site_url_listesi("https://127.0.0.1/", yetkili=True)
        with pytest.raises(ValueError, match="public HTTPS"):
            web_assets.site_url_listesi("http://site.example.org/", yetkili=True)
    get.assert_not_called()
