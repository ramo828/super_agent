"""Markdown → reportlab flowables + belge_olustur (2.12.0)."""
from __future__ import annotations

import html
import re
from pathlib import Path

from .guvenlik import yol_guvenli


def markdown_parcala(md: str) -> list[dict]:
    """Basit MD → blok listesi: heading, para, code, list, image."""
    bloklar = []
    lines = (md or "").splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("```"):
            lang = ln[3:].strip()
            i += 1
            buf = []
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i])
                i += 1
            bloklar.append({"tur": "code", "dil": lang, "metin": "\n".join(buf)})
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            bloklar.append({"tur": "heading", "seviye": len(m.group(1)), "metin": m.group(2).strip()})
            i += 1
            continue
        if re.match(r"^[-*]\s+", ln):
            items = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i]):
                items.append(re.sub(r"^[-*]\s+", "", lines[i]))
                i += 1
            bloklar.append({"tur": "list", "ogeler": items})
            continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", ln)
        if m:
            bloklar.append({"tur": "image", "alt": m.group(1), "yol": m.group(2)})
            i += 1
            continue
        if not ln.strip():
            i += 1
            continue
        buf = [ln]
        i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith("#") and not lines[i].startswith("```"):
            if re.match(r"^[-*]\s+", lines[i]) or re.match(r"^!\[", lines[i]):
                break
            buf.append(lines[i])
            i += 1
        bloklar.append({"tur": "para", "metin": " ".join(buf)})
    return bloklar


def inline_isaretle(metin: str) -> str:
    """**kalın** *italik* `kod` → basit etiket (PDF motoru çözer)."""
    metin = html.escape(metin)
    metin = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", metin)
    metin = re.sub(r"(?<!\*)\*(.+?)\*(?!\*)", r"<i>\1</i>", metin)
    metin = re.sub(r"`([^`]+)`", r"<font face='Courier' size='9'>\1</font>", metin)
    return metin


def belge_olustur(
    kaynak: str | Path,
    cikti_yolu: str | Path,
    docspec: dict | None = None,
    baslik: str = "Belge",
    yazar: str = "Super Agent",
) -> dict:
    """drafts klasörü veya tek md dosyasından PDF üret. İçerik argüman olarak değil dosyadan."""
    from .docspec import docspec_varsayilan

    try:
        kaynak = yol_guvenli(kaynak)
        cikti_yolu = yol_guvenli(cikti_yolu, yazma=True)
    except PermissionError as exc:
        return {"basarili": False, "hata": str(exc)}
    spec = docspec or docspec_varsayilan()
    md_parts = []
    if kaynak.is_dir():
        for f in sorted(kaynak.glob("*.md")):
            try:
                f = yol_guvenli(f)
            except PermissionError as exc:
                return {"basarili": False, "hata": str(exc)}
            md_parts.append(f.read_text(encoding="utf-8", errors="replace"))
    elif kaynak.is_file():
        md_parts.append(kaynak.read_text(encoding="utf-8", errors="replace"))
    else:
        return {"basarili": False, "hata": f"kaynak yok: {kaynak}"}

    md = "\n\n".join(md_parts)
    bloklar = markdown_parcala(md)

    try:
        from reportlab.lib.pagesizes import A4, A5, A3, letter
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (
            SimpleDocTemplate, Paragraph, Spacer, Preformatted, PageBreak,
        )
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except ImportError as e:
        return {"basarili": False, "hata": f"reportlab yok: {e}", "blok": len(bloklar), "UYGULANMADI": "reportlab"}

    page_map = {"A4": A4, "A5": A5, "A3": A3, "Letter": letter}
    pagesize = page_map.get(spec.get("sayfa_boyutu", "A4"), A4)

    # font
    font_name = "Helvetica"
    for aday in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        if Path(aday).exists():
            try:
                pdfmetrics.registerFont(TTFont("DocFont", aday))
                font_name = "DocFont"
                break
            except Exception:
                pass

    styles = getSampleStyleSheet()
    body = ParagraphStyle("BodyTR", parent=styles["Normal"], fontName=font_name, fontSize=spec.get("yazi_tipi", {}).get("boyut", 11), leading=16)
    h1 = ParagraphStyle("H1TR", parent=styles["Heading1"], fontName=font_name, fontSize=16, spaceAfter=10)
    h2 = ParagraphStyle("H2TR", parent=styles["Heading2"], fontName=font_name, fontSize=13, spaceAfter=8)

    story = []
    if spec.get("kapak", True):
        story.append(Paragraph(html.escape(baslik), h1))
        story.append(Paragraph(html.escape(yazar), body))
        story.append(Spacer(1, 12))
        if spec.get("icindekiler"):
            story.append(Paragraph("İçindekiler", h2))
            for b in bloklar:
                if b["tur"] == "heading":
                    story.append(Paragraph(html.escape(b["metin"]), body))
            story.append(PageBreak())

    for b in bloklar:
        if b["tur"] == "heading":
            st = h1 if b["seviye"] <= 1 else h2
            story.append(Paragraph(html.escape(b["metin"]), st))
        elif b["tur"] == "para":
            story.append(Paragraph(inline_isaretle(b["metin"]), body))
            story.append(Spacer(1, 6))
        elif b["tur"] == "code":
            # kesme yok — Preformatted uzun satırları tutar
            story.append(Preformatted(b["metin"], ParagraphStyle("Code", fontName="Courier", fontSize=8, leading=10)))
            story.append(Spacer(1, 6))
        elif b["tur"] == "list":
            for it in b["ogeler"]:
                story.append(Paragraph("• " + inline_isaretle(it), body))

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)

    def _sayfa_no(canvas, doc):
        if spec.get("sayfa_numarasi"):
            canvas.saveState()
            canvas.setFont("Helvetica", 9)
            canvas.drawCentredString(pagesize[0] / 2, 12 * mm, str(doc.page))
            canvas.restoreState()

    doc = SimpleDocTemplate(str(cikti_yolu), pagesize=pagesize)
    doc.build(story, onFirstPage=_sayfa_no, onLaterPages=_sayfa_no)
    return {
        "basarili": True,
        "dosya": str(cikti_yolu),
        "sayfa_boyutu": spec.get("sayfa_boyutu"),
        "blok": len(bloklar),
        "font": font_name,
        "boyut": cikti_yolu.stat().st_size,
    }
