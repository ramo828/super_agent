"""Ollama istemcisi + model çıktısından araç çağrısı/JSON ayıklama yardımcıları.

2.9.0 değişiklikleri:
- metinden_tool_yakala: regex yerine parantez dengeli JSON ayrıştırma (kod içindeki '}}' artık sorun değil)
- json_cikar: modelin etrafına yazdığı metin/```json çitlerini temizleyip ilk geçerli JSON'u döndürür
- ollama_chat: hata gövdesini gösterir, geçici hatalarda yeniden dener, 'araç desteklemiyor' modellerde
  metin protokolüne düşer, bağlam penceresini içeriğe göre büyütür, modele geri gönderilen mesajları temizler
- model_var_mi: yükseltme (escalation) modeli kurulu değilse kullanılmaz
"""
import json
import random
import re
import threading
import time
from collections.abc import Callable

import requests

from . import config
from .config import NO_PROXY


class OllamaHata(RuntimeError):
    def __init__(self, mesaj: str, kod: int | None = None, govde: str = ""):
        super().__init__(mesaj)
        self.kod = kod
        self.govde = govde


# ---------------------------------------------------------------- JSON yardımcıları
_DEC = json.JSONDecoder()


def _json_adaylari(metin: str):
    """metin içindeki her '{' / '[' konumundan geçerli bir JSON değeri çözmeyi dener."""
    i, n = 0, len(metin)
    while i < n:
        ch = metin[i]
        if ch in "{[":
            try:
                obj, son = _DEC.raw_decode(metin, i)
                yield obj, i, son
                i = son
                continue
            except ValueError:
                pass
        i += 1


def json_cikar(metin: str, beklenen: type | tuple | None = None):
    """Metindeki ilk geçerli JSON değerini döndürür (yoksa None). `beklenen`: dict / list / (dict, list)."""
    if not metin:
        return None
    temiz = re.sub(r"```(?:json|JSON)?", "", metin)
    for obj, _, _ in _json_adaylari(temiz):
        if beklenen is None or isinstance(obj, beklenen):
            return obj
    return None


def _cagri_mi(d) -> tuple[str, object] | None:
    if not isinstance(d, dict):
        return None
    if isinstance(d.get("function"), dict):
        d = d["function"]
    ad = d.get("name") or d.get("tool") or d.get("tool_name")
    if not isinstance(ad, str) or not ad:
        return None
    if "arguments" in d:
        args = d["arguments"]
    elif "parameters" in d:
        args = d["parameters"]
    elif "args" in d:
        args = d["args"]
    else:
        return None
    return ad, args


def metinden_tool_yakala(metin: str) -> list[dict]:
    """Yalnızca tek ve açık JSON yanıtındaki araç çağrılarını yakalar."""
    if not metin:
        return []
    temiz = metin.strip()
    fence = re.fullmatch(r"```(?:json|JSON)?\s*(.*?)\s*```", temiz, re.DOTALL)
    if fence:
        temiz = fence.group(1).strip()
    try:
        data = json.loads(temiz)
    except (TypeError, ValueError):
        return []
    items = data if isinstance(data, list) else [data]
    cagrilar = []
    for item in items:
        bulunan = _cagri_mi(item)
        if not bulunan:
            return []
        ad, args = bulunan
        if not isinstance(args, dict) or not ad:
            return []
        cagrilar.append({"function": {"name": ad, "arguments": args}})
    return cagrilar


def arac_cagrisi_gibi_mi(metin: str) -> bool:
    """İçerik araç çağrısına benziyor ama ayrıştırılamadıysa True (başarı sayılmamalı)."""
    t = metin or ""
    return bool(re.search(r'"name"\s*:\s*"[\w.-]+"', t) and re.search(r'"(arguments|parameters)"\s*:', t))


# ---------------------------------------------------------------- Ollama
_TAG_CACHE: dict = {"zaman": 0.0, "modeller": None}


def _taban_url() -> str:
    return config.OLLAMA_URL.split("/api/")[0]


def kurulu_modeller(yenile: bool = False) -> set[str] | None:
    """Ollama'da kurulu model adları. Sunucuya ulaşılamazsa None (bilinmiyor)."""
    if not yenile and _TAG_CACHE["modeller"] is not None and time.time() - _TAG_CACHE["zaman"] < 60:
        return _TAG_CACHE["modeller"]
    try:
        r = requests.get(_taban_url() + "/api/tags", proxies=NO_PROXY, timeout=5)
        r.raise_for_status()
        adlar = {m.get("name", "") for m in r.json().get("models", [])}
        _TAG_CACHE.update({"zaman": time.time(), "modeller": adlar})
        return adlar
    except Exception:
        return None


def model_var_mi(model: str) -> bool:
    """Model kurulu mu? Kontrol yapılamıyorsa True döner (iyimser)."""
    if not model:
        return False
    adlar = kurulu_modeller()
    if adlar is None:
        return True
    return model in adlar or f"{model}:latest" in adlar or any(a.split(":")[0] == model for a in adlar if ":" not in model)


def _mesajlari_temizle(mesajlar: list) -> list:
    """Ollama'ya yalnızca tanıdığı alanları gönder (_model, thinking vb. dışarıda kalır)."""
    izinli = ("role", "content", "tool_calls", "tool_name", "images")
    out = []
    for m in mesajlar:
        if not isinstance(m, dict):
            continue
        d = {k: m[k] for k in izinli if k in m and m[k] is not None}
        d.setdefault("content", "")
        out.append(d)
    return out


def tool_protokol_metni(tools: list[dict]) -> str:
    satirlar = []
    for t in tools or []:
        f = t.get("function", {})
        props = ", ".join((f.get("parameters", {}).get("properties") or {}).keys())
        satirlar.append(f"- {f.get('name')}({props}): {str(f.get('description', ''))[:90]}")
    return (
        "ARAÇ PROTOKOLÜ: Araç çağırmak için YALNIZCA şu biçimde JSON yaz, başka metin ekleme:\n"
        '{"name": "<arac_adi>", "arguments": {"<parametre>": "<değer>"}}\n'
        "Kullanılabilir araçlar:\n" + "\n".join(satirlar)
    )


def _arac_mesajlarini_metne_cevir(mesajlar: list) -> list:
    out = []
    for m in mesajlar:
        if m.get("role") == "tool":
            out.append({"role": "user", "content": f"[ARAÇ SONUCU {m.get('tool_name', '')}]\n{m.get('content', '')}"})
        elif m.get("tool_calls"):
            cagrilar = [{"name": c.get("function", {}).get("name"), "arguments": c.get("function", {}).get("arguments")}
                        for c in m["tool_calls"]]
            out.append({"role": "assistant", "content": (m.get("content") or "") + json.dumps(cagrilar, ensure_ascii=False)})
        else:
            out.append(m)
    return out


def _tahmini_token(mesajlar: list, tools: list | None) -> int:
    kar = sum(len(str(m.get("content", ""))) for m in mesajlar)
    if tools:
        kar += len(json.dumps(tools, ensure_ascii=False))
    return kar // 3 + 64


def _akisi_oku(
    response,
    deadline: float,
    progress_callback: Callable[[float], None] | None = None,
    started_at: float | None = None,
    thinking_callback: Callable[[], None] | None = None,
) -> dict:
    """Read Ollama's newline-delimited response while preserving its final message shape."""
    iter_lines = getattr(response, "iter_lines", None)
    if not callable(iter_lines):
        data = response.json()
        message = data.get("message") if isinstance(data, dict) else None
        if thinking_callback and isinstance(message, dict) and any(
            message.get(key) for key in ("thinking", "reasoning", "reasoning_content")
        ):
            thinking_callback()
        return data

    started_at = time.monotonic() if started_at is None else started_at
    message: dict = {}
    content: list[str] = []
    thinking: list[str] = []
    last_chunk: dict = {}
    got_done = False

    try:
        for line in iter_lines():
            if time.monotonic() > deadline:
                raise OllamaHata("Ollama total request budget exceeded while streaming")
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except (TypeError, ValueError) as error:
                raise OllamaHata("Ollama returned an invalid streaming response") from error
            if not isinstance(chunk, dict):
                raise OllamaHata("Ollama returned an invalid streaming response")
            partial = chunk.get("message") or {}
            if not isinstance(partial, dict):
                raise OllamaHata("Ollama returned an invalid message chunk")
            for key in ("content",):
                value = partial.get(key)
                if isinstance(value, str) and value:
                    content.append(value)
            for key in ("thinking", "reasoning", "reasoning_content"):
                value = partial.get(key)
                if isinstance(value, str) and value:
                    thinking.append(value)
                    if thinking_callback:
                        thinking_callback()
            for key, value in partial.items():
                if key not in {"content", "thinking", "reasoning", "reasoning_content"}:
                    message[key] = value
            last_chunk = chunk
            if progress_callback:
                progress_callback(max(0.0, time.monotonic() - started_at))
            got_done = bool(chunk.get("done"))
    except OllamaHata:
        raise
    except (requests.ConnectionError, requests.Timeout) as error:
        if time.monotonic() > deadline:
            raise OllamaHata("Ollama total request budget exceeded while streaming") from error
        raise OllamaHata("Ollama streaming response connection failed") from error
    except (AttributeError, OSError) as error:
        raise OllamaHata("Ollama streaming response ended unexpectedly") from error

    if not got_done:
        raise OllamaHata("Ollama streaming response ended before completion")
    message["content"] = "".join(content)
    if thinking:
        message["thinking"] = "".join(thinking)
    return {**last_chunk, "message": message}


def _yeniden_deneme_bekle(deneme: int, deadline: float) -> None:
    kalan = deadline - time.monotonic()
    if kalan <= 0:
        return
    tavan = min(4.0, 0.5 * (2 ** deneme))
    time.sleep(min(random.uniform(tavan / 2, tavan), kalan))


def ollama_chat(model: str, messages: list, tools: list | None = None, temperature: float = 0.2,
                num_predict: int | None = None, json_modu: bool = False,
                timeout_budget: float | None = None,
                progress_callback: Callable[[float], None] | None = None,
                thinking_callback: Callable[[], None] | None = None) -> dict:
    """Stream Ollama output, expose safe progress callbacks, and raise OllamaHata on failure."""
    mesajlar = _mesajlari_temizle(messages)
    tahmin = num_predict or config.NUM_PREDICT
    total_budget = config.LLM_TIMEOUT if timeout_budget is None else max(0.0, timeout_budget)
    deadline = time.monotonic() + total_budget
    gerekli = _tahmini_token(mesajlar, tools) + tahmin + 256
    agir_modeller = {getattr(config, "PLANNER_ESCALATION", ""), getattr(config, "EXECUTOR_ESCALATION", "")}
    agir = model in agir_modeller
    ctx_sinir = min(config.NUM_CTX_MAKS, config.ESCALATION_NUM_CTX) if agir else config.NUM_CTX_MAKS
    ctx_baslangic = min(config.NUM_CTX, ctx_sinir)
    ctx = min(max(ctx_baslangic, ((gerekli + 1023) // 1024) * 1024), ctx_sinir)

    def _payload(msgs, arac):
        p = {
            "model": model,
            "messages": msgs,
            "stream": True,
            "keep_alive": config.ESCALATION_KEEP_ALIVE if agir else config.KEEP_ALIVE,
            "options": {"temperature": temperature, "num_ctx": ctx, "num_predict": tahmin},
        }
        if re.search(r"(?:qwen3|deepseek-r1|qwq|gemma4|claude-coder|reason|think)", model, re.I):
            p["think"] = config.OLLAMA_THINKING
        if arac:
            p["tools"] = arac
        if json_modu and not arac:
            p["format"] = "json"
        return p

    arac_kullan = tools
    metin_protokolu = False
    son_hata: Exception | None = None
    data = None
    for deneme in range(max(1, config.LLM_DENEME)):
        kalan = deadline - time.monotonic()
        if kalan <= 0 or (son_hata is not None and kalan <= 1):
            break
        request_timeout = min(config.LLM_TIMEOUT, kalan)
        msgs = mesajlar
        if metin_protokolu:
            msgs = _arac_mesajlarini_metne_cevir(mesajlar)
            ek = tool_protokol_metni(tools or [])
            if msgs and msgs[0].get("role") == "system":
                msgs = [{**msgs[0], "content": msgs[0]["content"] + "\n\n" + ek}] + msgs[1:]
            else:
                msgs = [{"role": "system", "content": ek}] + msgs
        request_started_at = time.monotonic()
        if progress_callback:
            progress_callback(0.0)
        deadline_timer = None
        try:
            resp = requests.post(config.OLLAMA_URL, json=_payload(msgs, None if metin_protokolu else arac_kullan),
                                 proxies=NO_PROXY, timeout=request_timeout, stream=True)
            deadline_timer = threading.Timer(
                max(0.0, deadline - time.monotonic()),
                getattr(resp, "close", lambda: None),
            )
            deadline_timer.daemon = True
            deadline_timer.start()
            try:
                if resp.status_code == 200:
                    data = _akisi_oku(
                        resp,
                        deadline,
                        progress_callback,
                        request_started_at,
                        thinking_callback,
                    )
                    break
                govde = (resp.text or "")[:500]
            finally:
                if deadline_timer:
                    deadline_timer.cancel()
                close = getattr(resp, "close", None)
                if callable(close):
                    close()
        except requests.RequestException as e:
            if deadline_timer:
                deadline_timer.cancel()
            son_hata = OllamaHata(f"Ollama'ya ulaşılamadı ({config.OLLAMA_URL}): {e}. `ollama serve` çalışıyor mu?")
            if deadline - time.monotonic() <= 1:
                break
            _yeniden_deneme_bekle(deneme, deadline)
            continue
        if data is not None:
            break
        if resp.status_code == 400 and "support tools" in govde.lower() and tools and not metin_protokolu:
            metin_protokolu = True  # model araç API'sini desteklemiyor → metin protokolü
            son_hata = OllamaHata(govde, resp.status_code, govde)
            continue
        if resp.status_code == 404:
            raise OllamaHata(f"Model bulunamadı: {model}. `ollama pull {model}` ile kur. ({govde})", 404, govde)
        if resp.status_code >= 500:
            son_hata = OllamaHata(f"Ollama sunucu hatası {resp.status_code}: {govde}", resp.status_code, govde)
            if deadline - time.monotonic() <= 1:
                break
            _yeniden_deneme_bekle(deneme, deadline)
            continue
        raise OllamaHata(f"Ollama hata {resp.status_code}: {govde}", resp.status_code, govde)
    if data is None:
        if deadline <= time.monotonic():
            raise OllamaHata(f"Ollama total request budget exceeded ({total_budget:.2f}s)") from son_hata
        raise son_hata or OllamaHata("Ollama yanıt vermedi")

    msg = data.get("message") or {}
    thinking = (
        msg.get("thinking")
        or msg.get("reasoning")
        or msg.get("reasoning_content")
        or data.get("thinking")
        or data.get("reasoning")
    )
    content = msg.get("content") or ""
    m = re.search(r"<think>(.*?)</think>", content, re.DOTALL | re.I)
    if m and not thinking:
        thinking = m.group(1).strip()
        content = (content[: m.start()] + content[m.end():]).strip()
    out = dict(msg)
    out["content"] = content
    if thinking:
        out["thinking"] = thinking
        if thinking_callback:
            thinking_callback()
    out["_model"] = model
    if data.get("done_reason") == "length":
        out["_kesildi"] = True  # num_predict yetmedi: çıktı yarım olabilir
    return out


def thinking_log(msg: dict) -> str:
    """Return a safe progress status without exposing private chain-of-thought."""
    th = (msg or {}).get("thinking")
    model = (msg or {}).get("_model") or "?"
    calls = len((msg or {}).get("tool_calls") or [])
    durum = "iç muhakeme gizli" if th and str(th).strip() else "yanıt hazırlanıyor"
    if calls:
        durum += f"; {calls} araç çağrısı"
    return f"[MODEL DURUMU | model={model}] {durum}. Plan, araç adımları ve doğrulama sonucu görünür."
