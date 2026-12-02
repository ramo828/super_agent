"""Search adapters using DuckDuckGo HTML or configured official search APIs."""
from __future__ import annotations

import base64
import json
import os
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlencode

from . import config
from .safe_http import request as safe_http_request

_ALIASES = {
    "ddg": "duckduckgo",
    "duckduckgo": "duckduckgo",
    "google": "google",
    "bing": "bing",
    "yandex": "yandex",
}


def available_engines() -> list[str]:
    engines = ["duckduckgo"]
    if os.getenv("SUPER_AGENT_GOOGLE_API_KEY") and os.getenv("SUPER_AGENT_GOOGLE_CSE_ID"):
        engines.append("google")
    if os.getenv("SUPER_AGENT_BING_API_KEY"):
        engines.append("bing")
    if os.getenv("SUPER_AGENT_YANDEX_API_KEY") and os.getenv("SUPER_AGENT_YANDEX_FOLDER_ID"):
        engines.append("yandex")
    return engines


def _clean_results(values: list[dict], limit: int) -> list[dict]:
    result = []
    seen = set()
    for item in values:
        url = str(item.get("url") or "").strip()
        if not url.startswith(("https://", "http://")) or url in seen:
            continue
        seen.add(url)
        result.append({
            "title": re.sub(r"\s+", " ", str(item.get("title") or "")).strip()[:300],
            "url": url,
            "snippet": re.sub(r"\s+", " ", str(item.get("snippet") or "")).strip()[:1200],
        })
        if len(result) >= limit:
            break
    return result


def _request_json(method: str, url: str, *, params=None, headers=None, json_data=None) -> dict:
    if params:
        url += ("&" if "?" in url else "?") + urlencode(params)
    response = safe_http_request(
        method, url, headers=headers, json_data=json_data,
        timeout=config.WEB_TIMEOUT, max_bytes=2_000_000,
    )
    response.raise_for_status()
    return json.loads(response.text)


def _google(query: str, limit: int) -> list[dict]:
    data = _request_json(
        "GET",
        "https://www.googleapis.com/customsearch/v1",
        params={
            "key": os.environ["SUPER_AGENT_GOOGLE_API_KEY"],
            "cx": os.environ["SUPER_AGENT_GOOGLE_CSE_ID"],
            "q": query,
            "num": min(limit, 10),
        },
        headers={"User-Agent": config.WEB_USER_AGENT},
    )
    return _clean_results([
        {"title": item.get("title"), "url": item.get("link"), "snippet": item.get("snippet")}
        for item in data.get("items", [])
    ], limit)


def _bing(query: str, limit: int) -> list[dict]:
    data = _request_json(
        "GET",
        "https://api.bing.microsoft.com/v7.0/search",
        params={"q": query, "count": min(limit, 50), "responseFilter": "Webpages"},
        headers={
            "Ocp-Apim-Subscription-Key": os.environ["SUPER_AGENT_BING_API_KEY"],
            "User-Agent": config.WEB_USER_AGENT,
        },
    )
    return _clean_results([
        {"title": item.get("name"), "url": item.get("url"), "snippet": item.get("snippet")}
        for item in data.get("webPages", {}).get("value", [])
    ], limit)


def _yandex(query: str, limit: int) -> list[dict]:
    data = _request_json(
        "POST",
        "https://searchapi.api.cloud.yandex.net/v2/web/search",
        headers={
            "Authorization": f"Api-Key {os.environ['SUPER_AGENT_YANDEX_API_KEY']}",
            "Content-Type": "application/json",
            "User-Agent": config.WEB_USER_AGENT,
        },
        json_data={
            "folderId": os.environ["SUPER_AGENT_YANDEX_FOLDER_ID"],
            "query": {"searchType": "SEARCH_TYPE_COM", "queryText": query},
        },
    )
    results = []
    raw = data.get("rawData")
    if isinstance(raw, str):
        try:
            xml = base64.b64decode(raw, validate=True)
            root = ET.fromstring(xml)
            for group in root.findall(".//group"):
                doc = group.find("doc")
                if doc is None:
                    continue
                title = " ".join(doc.findtext("title", default="").split())
                url = doc.findtext("url", default="")
                passage = doc.findtext("passages/passage", default="")
                results.append({"title": title, "url": url, "snippet": passage})
        except (ValueError, ET.ParseError):
            pass
    return _clean_results(results, limit)


def search(query: str, engine: str, limit: int = 5) -> dict:
    normalized = _ALIASES.get((engine or "").lower())
    if not normalized:
        return {"engine": engine, "query": query, "results": [], "error": "Unsupported search provider."}
    if normalized not in available_engines():
        return {
            "engine": normalized,
            "query": query,
            "results": [],
            "error": f"{normalized} requires its documented API credentials in environment variables.",
        }
    limit = max(1, min(int(limit), 10))
    try:
        if normalized == "duckduckgo":
            from .araclar.web import web_ara
            data = json.loads(web_ara(query, limit))
            results = _clean_results([
                {"title": item.get("baslik"), "url": item.get("url"), "snippet": item.get("ozet")}
                for item in data.get("sonuclar", [])
            ], limit)
            return {"engine": normalized, "query": query, "results": results, **({"error": data["hata"]} if data.get("hata") else {})}
        provider = {"google": _google, "bing": _bing, "yandex": _yandex}[normalized]
        return {"engine": normalized, "query": query, "results": provider(query, limit)}
    except (OSError, ValueError, KeyError) as exc:
        message = str(exc)
        for name in (
            "SUPER_AGENT_GOOGLE_API_KEY", "SUPER_AGENT_BING_API_KEY", "SUPER_AGENT_YANDEX_API_KEY",
        ):
            secret = os.getenv(name)
            if secret:
                message = message.replace(secret, "[REDACTED]")
        message = re.sub(r"(?i)([?&](?:key|api[_-]?key)=)[^&\s]+", r"\1[REDACTED]", message)
        return {"engine": normalized, "query": query, "results": [], "error": message[:400]}


def search_many(query: str, engines: list[str] | None = None, limit: int = 5) -> list[dict]:
    requested = engines or ["auto"]
    providers = available_engines() if any(item.lower() in ("auto", "all") for item in requested) else requested
    results = []
    for engine in dict.fromkeys(providers):
        results.append(search(query, engine, limit))
    return results
