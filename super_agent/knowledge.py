"""Kalıcı bilgi tabanı: SQLite + FTS5 (BM25). Ek bağımlılık yok, GPU/VRAM kullanmaz.

Tür (kind) değerleri:
  olay        : konuşma turları (kullanıcı/agent)
  tercih      : kullanıcı tercihleri / kalıcı talimatlar
  bilgi       : açıkça öğrenilen bilgiler / damıtılmış gerçekler
  kod         : yazılan/okunan kodun özeti (+ kısa parça)
  kod_ornegi  : dokümanlardan çıkarılan kod örnekleri
  dokuman     : makale / doküman / web sayfası parçaları
  ozet        : bir kaynağın özeti
  gorev       : tamamlanan görev özeti
  yontem      : başarılı plan (tekrar kullanılabilir yöntem)
  ders        : hatalardan çıkarılan dersler
  kaynak      : görülen URL'ler
Bu modüldeki fonksiyonlar hata fırlatmamaya çalışır; hafıza sorunu agent'ı durdurmamalı.
"""
import hashlib
import logging
import math
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config

DB_YOLU: Path = config.KNOWLEDGE_DB   # benchmark geçici DB için değiştirebilir
_LOGGER = logging.getLogger(__name__)

TUR_AGIRLIK = {
    "tercih": 1.6, "bilgi": 1.5, "ders": 1.4, "yontem": 1.3, "kod_ornegi": 1.25,
    "ozet": 1.2, "kod": 1.1, "dokuman": 1.0, "gorev": 1.0, "kaynak": 0.7, "olay": 0.8,
}
DURAK = set("""ve veya ile bir bu şu o da de ki mi mı mu mü için ama gibi daha çok en ne nasıl neden
the a an of to in on for and or is are was be it this that with as at by from i you we ben sen biz siz
olan olarak var yok şey""".split())


def _simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def _baglan():
    yol = Path(DB_YOLU)
    yol.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(yol), timeout=10)
    con.row_factory = sqlite3.Row
    try:
        _sema(con)
        yield con
        con.commit()
    finally:
        con.close()


_FTS_VAR: dict[str, bool] = {}


def _sema(con: sqlite3.Connection) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, source TEXT, title TEXT, content TEXT,
        tags TEXT, session TEXT, created TEXT, last_used TEXT, use_count INTEGER DEFAULT 0,
        importance REAL DEFAULT 1.0, hash TEXT UNIQUE, anahtar TEXT UNIQUE)""")
    con.execute("""CREATE TABLE IF NOT EXISTS olcumler(
        id INTEGER PRIMARY KEY AUTOINCREMENT, kategori TEXT, ad TEXT, deger REAL, basarili INTEGER, zaman TEXT)""")
    con.execute("CREATE INDEX IF NOT EXISTS ix_kind ON notes(kind)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_source ON notes(source)")
    anahtar = str(DB_YOLU)
    if anahtar not in _FTS_VAR:
        try:
            con.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                title, content, tags, source, tokenize='unicode61 remove_diacritics 2')""")
            _FTS_VAR[anahtar] = True
        except sqlite3.OperationalError:
            _FTS_VAR[anahtar] = False


def _fts(con) -> bool:
    return _FTS_VAR.get(str(DB_YOLU), False)


def _norm(metin: str) -> str:
    return (metin or "").replace("İ", "i").replace("I", "ı").lower()


def jetonlar(metin: str) -> list[str]:
    return [t for t in re.findall(r"[\wçğıöşüÇĞİÖŞÜ]+", _norm(metin)) if len(t) > 1 and t not in DURAK]


def _kok(tok: str) -> str:
    """Türkçe ekleri için ucuz 'kök' yaklaşımı: uzun kelimeleri ilk 5 harfe kırp (prefix eşleşme)."""
    return tok[:5] if len(tok) > 6 else tok


def anahtar_kelimeler(metin: str, n: int = 6) -> list[str]:
    sayac: dict[str, int] = {}
    for t in jetonlar(metin):
        if len(t) > 3 and not t.isdigit():
            sayac[t] = sayac.get(t, 0) + 1
    return [k for k, _ in sorted(sayac.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


def _hash(kind: str, content: str) -> str:
    return hashlib.sha1(f"{kind}|{' '.join(content.split())}".encode("utf-8")).hexdigest()


def ekle(kind: str, content: str, title: str = "", source: str = "", tags: str = "",
         session: str | None = None, importance: float = 1.0, anahtar: str | None = None) -> int | None:
    """Not ekler. Aynı içerik varsa tekrar eklemez (önemi yükseltir). anahtar verilirse upsert yapar."""
    content = (content or "").strip()
    if not content:
        return None
    try:
        with _baglan() as con:
            h = _hash(kind, content)
            var = con.execute("SELECT id, importance, content FROM notes WHERE hash=?", (h,)).fetchone()
            if var:
                if " ".join(var["content"].split()) != " ".join(content.split()):
                    _LOGGER.error("Knowledge hash collision detected; note was not stored.")
                    return None
                con.execute("UPDATE notes SET importance=?, last_used=? WHERE id=?",
                            (max(var["importance"], importance), _simdi(), var["id"]))
                return var["id"]
            if anahtar:
                eski = con.execute("SELECT id FROM notes WHERE anahtar=?", (anahtar,)).fetchone()
                if eski:
                    con.execute("""UPDATE notes SET kind=?, source=?, title=?, content=?, tags=?, importance=?,
                                   hash=?, created=? WHERE id=?""",
                                (kind, source, title, content, tags, importance, h, _simdi(), eski["id"]))
                    if _fts(con):
                        con.execute("DELETE FROM notes_fts WHERE rowid=?", (eski["id"],))
                        con.execute("INSERT INTO notes_fts(rowid,title,content,tags,source) VALUES(?,?,?,?,?)",
                                    (eski["id"], title, content, tags, source))
                    return eski["id"]
            cur = con.execute(
                """INSERT INTO notes(kind,source,title,content,tags,session,created,last_used,use_count,importance,hash,anahtar)
                   VALUES(?,?,?,?,?,?,?,?,0,?,?,?)""",
                (kind, source, title, content, tags, session, _simdi(), _simdi(), importance, h, anahtar))
            nid = cur.lastrowid
            if _fts(con):
                con.execute("INSERT INTO notes_fts(rowid,title,content,tags,source) VALUES(?,?,?,?,?)",
                            (nid, title, content, tags, source))
            return nid
    except Exception:
        _LOGGER.exception("Knowledge note insert failed.")
        return None


def _fts_sorgusu(sorgu: str) -> str:
    parcalar = []
    for t in dict.fromkeys(jetonlar(sorgu)):
        k = _kok(t)
        parcalar.append(f'"{k}"*' if k != t or len(t) > 4 else f'"{t}"')
    return " OR ".join(parcalar[:24])


def ara(sorgu: str, k: int = 5, kinds: list[str] | tuple[str, ...] | None = None,
        haric_son_olaylar: tuple[str, str] | None = None, kullanimi_isle: bool = True) -> list[dict]:
    """Sorguya en alakalı notları döner. haric_son_olaylar=(oturum_id, zaman): o zamandan sonraki
    aynı-oturum olay notları atlanır (zaten bağlamda oldukları için)."""
    jt = jetonlar(sorgu)
    if not jt:
        return []
    try:
        with _baglan() as con:
            adaylar: list[tuple[sqlite3.Row, float]] = []
            if _fts(con):
                try:
                    satirlar = con.execute(
                        """SELECT n.*, bm25(notes_fts, 3.0, 1.0, 2.0, 1.0) AS skor FROM notes_fts
                           JOIN notes n ON n.id = notes_fts.rowid WHERE notes_fts MATCH ?
                           ORDER BY skor LIMIT 60""", (_fts_sorgusu(sorgu),)).fetchall()
                    adaylar = [(r, -float(r["skor"])) for r in satirlar]
                except sqlite3.OperationalError:
                    adaylar = []
            else:  # FTS5 yoksa basit örtüşme skoru
                kokler = {_kok(t) for t in jt}
                for r in con.execute("SELECT * FROM notes ORDER BY id DESC LIMIT 3000"):
                    kt = {_kok(t) for t in jetonlar(f"{r['title']} {r['content']} {r['tags']}")}
                    ort = len(kokler & kt)
                    if ort:
                        adaylar.append((r, ort / math.sqrt(len(kt) + 1) * 3))
            sonuc = []
            for r, skor in adaylar:
                if kinds and r["kind"] not in kinds:
                    continue
                if haric_son_olaylar and r["kind"] == "olay" and r["session"] == haric_son_olaylar[0] \
                        and r["created"] >= haric_son_olaylar[1]:
                    continue
                agirlik = TUR_AGIRLIK.get(r["kind"], 1.0) * (1 + 0.1 * min(r["use_count"], 5)) * (0.8 + 0.2 * min(r["importance"], 3))
                sonuc.append((skor * agirlik, dict(r)))
            sonuc.sort(key=lambda x: -x[0])
            secilen = [d for _, d in sonuc[:k]]
            if kullanimi_isle and secilen:
                con.executemany("UPDATE notes SET use_count=use_count+1, last_used=? WHERE id=?",
                                [(_simdi(), d["id"]) for d in secilen])
            for (_, d) in sonuc[:k]:
                d.pop("skor", None)
            return secilen
    except Exception:
        _LOGGER.exception("Knowledge search failed.")
        return []


def _kisalt(metin: str, n: int) -> str:
    metin = " ".join((metin or "").split())
    return metin if len(metin) <= n else metin[: n - 1] + "…"


def baglam_metni(sorgu: str, k: int = config.MEMORY_TOP_K, maks_karakter: int = config.MEMORY_CONTEXT_CHARS,
                 kinds=None, haric_son_olaylar=None) -> str:
    """Prompt'a eklenecek, karakter bütçesine sığan 'hatırladıklarım' metni (yoksa '')."""
    notlar = ara(sorgu, k=k, kinds=kinds, haric_son_olaylar=haric_son_olaylar)
    satirlar, toplam = [], 0
    for n in notlar:
        etiket = n["kind"] + (f" | {n['source']}" if n["source"] and n["kind"] != "olay" else "")
        baslik = f"{n['title']}: " if n["title"] else ""
        satir = f"- [{etiket}] {baslik}{_kisalt(n['content'], 420)}"
        if toplam + len(satir) > maks_karakter:
            break
        satirlar.append(satir)
        toplam += len(satir)
    return "\n".join(satirlar)


def parcala(metin: str, boyut: int = 900, ortusme: int = 120) -> list[str]:
    """Paragraf sınırlarına saygılı parçalama."""
    paragraflar = [p.strip() for p in re.split(r"\n\s*\n", metin or "") if p.strip()]
    parcalar, mevcut = [], ""
    for p in paragraflar:
        while len(p) > boyut:
            kes = p.rfind(". ", 0, boyut)
            kes = kes + 1 if kes > boyut // 2 else boyut
            if mevcut:
                parcalar.append(mevcut); mevcut = ""
            parcalar.append(p[:kes].strip())
            p = p[max(0, kes - ortusme):].strip()
        if len(mevcut) + len(p) + 2 <= boyut:
            mevcut = f"{mevcut}\n\n{p}" if mevcut else p
        else:
            if mevcut:
                parcalar.append(mevcut)
            mevcut = p
    if mevcut:
        parcalar.append(mevcut)
    return [p for p in parcalar if len(p) > 20]


def olcum_ekle(kategori: str, ad: str, deger: float = 0.0, basarili: bool = True) -> None:
    try:
        with _baglan() as con:
            con.execute("INSERT INTO olcumler(kategori,ad,deger,basarili,zaman) VALUES(?,?,?,?,?)",
                        (kategori, ad, float(deger), 1 if basarili else 0, _simdi()))
    except Exception:
        _LOGGER.exception("Knowledge metric insert failed.")
        pass


def olcum_ozeti(kategori: str, son: int = 40) -> dict:
    """Son N ölçümde başarı oranı; önceki N ile karşılaştırma (öğrenme eğrisi)."""
    try:
        with _baglan() as con:
            r = con.execute("SELECT basarili, deger FROM olcumler WHERE kategori=? ORDER BY id DESC LIMIT ?",
                            (kategori, son * 2)).fetchall()
    except Exception:
        _LOGGER.exception("Knowledge metric summary failed.")
        r = []
    yeni, eski = r[:son], r[son:]
    oran = lambda x: (sum(i["basarili"] for i in x) / len(x)) if x else None
    return {"adet": len(r), "son_basari": oran(yeni), "onceki_basari": oran(eski),
            "ort_sure": (sum(i["deger"] for i in yeni) / len(yeni)) if yeni else None}


def arac_istatistik() -> list[dict]:
    try:
        with _baglan() as con:
            return [dict(x) for x in con.execute(
                """SELECT ad, COUNT(*) AS cagri, SUM(basarili) AS basarili, ROUND(AVG(deger),2) AS ort_sure_sn
                   FROM olcumler WHERE kategori='arac' GROUP BY ad ORDER BY cagri DESC""")]
    except Exception:
        _LOGGER.exception("Knowledge tool statistics query failed.")
        return []


def istatistik() -> dict:
    try:
        with _baglan() as con:
            turler = {r["kind"]: r["n"] for r in con.execute("SELECT kind, COUNT(*) n FROM notes GROUP BY kind")}
            toplam = sum(turler.values())
            kaynak = con.execute("SELECT COUNT(DISTINCT source) c FROM notes WHERE source!=''").fetchone()["c"]
            kullanilan = con.execute("SELECT COUNT(*) c FROM notes WHERE use_count>0").fetchone()["c"]
            boyut = con.execute("SELECT COALESCE(SUM(LENGTH(content)),0) c FROM notes").fetchone()["c"]
        return {"toplam_not": toplam, "turler": turler, "farkli_kaynak": kaynak,
                "kullanilan_not": kullanilan, "icerik_karakter": boyut, "fts5": _FTS_VAR.get(str(DB_YOLU), False)}
    except Exception:
        _LOGGER.exception("Knowledge statistics query failed.")
        return {"toplam_not": 0, "turler": {}, "farkli_kaynak": 0, "kullanilan_not": 0, "icerik_karakter": 0, "fts5": False}


def kaynagi_sil(kaynak: str) -> int:
    try:
        with _baglan() as con:
            ids = [r["id"] for r in con.execute("SELECT id FROM notes WHERE source=?", (kaynak,))]
            for i in ids:
                con.execute("DELETE FROM notes WHERE id=?", (i,))
                if _fts(con):
                    con.execute("DELETE FROM notes_fts WHERE rowid=?", (i,))
            return len(ids)
    except Exception:
        _LOGGER.exception("Knowledge source deletion failed.")
        return 0


def bakim(
    maks_olay: int = config.MAX_OLAY_KAYDI,
    maks_dokuman: int = 10_000,
    maks_dokuman_karakter: int = 20_000_000,
) -> int:
    """Olay ve harici doküman yığınlarını sınırlı tutar; tercihler/bilgiler korunur."""
    try:
        with _baglan() as con:
            silinen = 0
            fazla = con.execute("SELECT COUNT(*) c FROM notes WHERE kind='olay'").fetchone()["c"] - maks_olay
            ids = [r["id"] for r in con.execute(
                "SELECT id FROM notes WHERE kind='olay' ORDER BY use_count ASC, id ASC LIMIT ?", (max(0, fazla),))]
            for i in ids:
                con.execute("DELETE FROM notes WHERE id=?", (i,))
                if _fts(con):
                    con.execute("DELETE FROM notes_fts WHERE rowid=?", (i,))
            silinen += len(ids)

            turler = ("dokuman", "kod_ornegi")
            toplam = con.execute(
                "SELECT COUNT(*) FROM notes WHERE kind IN (?, ?)", turler,
            ).fetchone()[0]
            karakter = con.execute(
                "SELECT COALESCE(SUM(LENGTH(content)), 0) FROM notes WHERE kind IN (?, ?)", turler,
            ).fetchone()[0]
            while toplam > maks_dokuman or karakter > maks_dokuman_karakter:
                eski = con.execute(
                    """SELECT id, LENGTH(content) AS karakter FROM notes
                       WHERE kind IN (?, ?) ORDER BY use_count ASC, importance ASC, id ASC LIMIT 1""",
                    turler,
                ).fetchone()
                if not eski:
                    break
                con.execute("DELETE FROM notes WHERE id=?", (eski["id"],))
                if _fts(con):
                    con.execute("DELETE FROM notes_fts WHERE rowid=?", (eski["id"],))
                toplam -= 1
                karakter -= eski["karakter"]
                silinen += 1
            return silinen
    except Exception:
        _LOGGER.exception("Knowledge maintenance failed.")
        return 0


def tur_sil(turler: list[str]) -> int:
    """Belirtilen türlerdeki tüm notları siler (örn. kirlenmiş 'yontem'/'ders' kayıtlarını temizlemek için)."""
    try:
        with _baglan() as con:
            ids = []
            for t in turler:
                ids += [r["id"] for r in con.execute("SELECT id FROM notes WHERE kind=?", (t,))]
            for i in ids:
                con.execute("DELETE FROM notes WHERE id=?", (i,))
                if _fts(con):
                    con.execute("DELETE FROM notes_fts WHERE rowid=?", (i,))
            return len(ids)
    except Exception:
        _LOGGER.exception("Knowledge type deletion failed.")
        return 0
