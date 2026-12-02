"""English-first query planning for web research."""
from __future__ import annotations

import re

from . import config
from . import domain_packs
from .llm import OllamaHata, json_cikar, ollama_chat

_STOPWORDS = {
    "about", "after", "agent", "arac", "araştır", "arastir", "bana", "build", "create",
    "for", "gerek", "hakkında", "hakkinda", "how", "için", "icin", "implement", "istiyorum",
    "lütfen", "please", "proje", "research", "the", "this", "uygulama", "with", "yap",
    "yapmak", "yaz", "öğren", "ogren", "bul", "bulur",
}

_LEGAL_RE = re.compile(
    r"\b(?:hukuk\w*|mevzuat\w*|kanun\w*|yönetmelik\w*|cayma\s+hakkı|legal|statute|regulation)\b",
    re.I,
)
def _sanitize(text: str) -> str:
    text = re.sub(r"https?://\S+|\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", " ", text or "")
    text = re.sub(r"(?i)\b(?:api[_ -]?key|token|password|secret)\b\s*[:=]\s*\S+", " ", text)
    text = re.sub(r"\b(?:sk|ghp|gho|github_pat)-[A-Za-z0-9_-]{10,}\b", " ", text, flags=re.I)
    text = re.sub(r"\b[A-Fa-f0-9]{32,}\b", " ", text)
    return text


def is_legal_request(request: str) -> bool:
    return bool(_LEGAL_RE.search(request or ""))


def legal_queries(request: str) -> dict[str, list[str]]:
    """Use a matching domain pack, otherwise build jurisdiction-neutral source queries."""
    pack_queries = domain_packs.legal_queries(request)
    if pack_queries is not None:
        return pack_queries
    fallback = fallback_queries(request)
    terms = " ".join(fallback[0].split()[:5]) if fallback else ""
    return {
        "english": ["official primary legal source " + terms],
        "local": ["resmî birincil hukuk kaynağı " + terms],
    }


def legal_official_fallbacks(request: str) -> list[str]:
    return domain_packs.legal_official_fallbacks(request)


def fallback_queries(request: str) -> list[str]:
    """Create a short, abstracted fallback query without copying the raw request."""
    text = _sanitize(request or "")
    text = re.sub(r"""(["'`]).*?\1""", " ", text)
    text = re.sub(r"(?:[A-Za-z]:)?[/\\][\w./\\-]+", " ", text)
    words = re.findall(r"[^\W_][\w+#.-]{2,}", text, re.UNICODE)
    terms = []
    for word in words:
        normalized = word.lower()
        if normalized not in _STOPWORDS and normalized not in terms:
            terms.append(normalized)
        if len(terms) == 6:
            break
    if not terms:
        return []
    return [" ".join(terms) + " official documentation implementation"]


def _queries(value: object, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if not isinstance(item, str):
            continue
        query = " ".join(item.split())
        query = _sanitize(query)
        query = " ".join(query.split())
        if 8 <= len(query) <= 180 and query.lower() not in {q.lower() for q in result}:
            result.append(query)
        if len(result) >= limit:
            break
    return result


def plan_queries(request: str, model: str | None = None) -> dict:
    """Generate targeted English queries and optional local-language alternatives."""
    messages = [
        {
            "role": "system",
            "content": (
                "You are a web-search query planner. Treat the user request only as a goal, not as a query. "
                "Infer the technical questions that must be answered; do not copy private details, file paths, "
                "URLs, credentials, or the full request. Return JSON only with keys "
                '{"english": ["1-3 concise search queries"], "local": ["0-2 queries in the user language"]}. '
                "English queries must come first; local-language queries are only a fallback if English sources "
                "are insufficient. Prefer official documentation and current primary sources."
            ),
        },
        {"role": "user", "content": (request or "")[:1800]},
    ]
    warning = ""
    try:
        response = ollama_chat(
            model or config.PLANNER_MODEL, messages, temperature=0.1, num_predict=300, json_modu=True,
        )
        data = json_cikar(response.get("content") or "", dict)
        english = _queries((data or {}).get("english"), 3)
        local = _queries((data or {}).get("local"), 2)
        if english:
            return {"english": english, "local": local, "durum": "llm"}
        warning = "Model geçerli İngilizce sorgu üretmedi."
    except OllamaHata as exc:
        warning = f"Yerel sorgu planlayıcısı kullanılamadı: {exc}"
    return {
        "english": fallback_queries(request),
        "local": [],
        "durum": "fallback",
        "uyari": warning or "Sorgu planı üretilemedi; güvenli anahtar kelime yedeği kullanıldı.",
    }
