"""Türkçe PDF oluşturma — reportlab / fpdf2 / txt yedek."""
import json
import re
from pathlib import Path
from datetime import datetime

from ..guvenlik import yol_guvenli
from ..registry import arac


def _temizle(m: str) -> str:
    return re.sub(r"[ \t]+", " ", (m or "")).strip()


def _paragraflar(icerik: str) -> list[str]:
    """Satırları paragraf ve kod bloklarına ayır."""
    satirlar = (icerik or "").replace("\r\n", "\n").split("\n")
    out, buf, kod = [], [], False
    for s in satirlar:
        if s.strip().startswith("```"):
            if kod:
                out.append("```\n" + "\n".join(buf) + "\n```")
                buf, kod = [], False
            else:
                if buf:
                    out.append("\n".join(buf))
                    buf = []
                kod = True
            continue
        if kod:
            buf.append(s)
        else:
            if not s.strip():
                if buf:
                    out.append("\n".join(buf))
                    buf = []
            else:
                buf.append(s)
    if buf:
        out.append(("```\n" if kod else "") + "\n".join(buf) + ("\n```" if kod else ""))
    return out


@arac("Bölümlü Türkçe PDF oluşturur. icerik uzun metin olabilir (\\n ile paragraflar).",
      grup="belge",
      anahtar=("pdf", "rapor", "belge oluştur", "belge olustur", "pdf yaz", "pdf oluştur", "pdf olustur", "kitap"),
      parametreler={"dosya_yolu": "Kaydedilecek .pdf yolu", "baslik": "Belge başlığı",
                    "icerik": "Ana metin", "yazar": "Yazar"})
def pdf_olustur(dosya_yolu: str, baslik: str = "Rapor", icerik: str = "", yazar: str = "Super Agent") -> str:
    yol = Path(dosya_yolu).expanduser()
    if yol.suffix.lower() != ".pdf":
        yol = yol.with_suffix(".pdf")
    try:
        yol = yol_guvenli(yol, yazma=True)
    except PermissionError as exc:
        return json.dumps({"hata": str(exc)}, ensure_ascii=False)
    yol.parent.mkdir(parents=True, exist_ok=True)

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.lib.colors import HexColor
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Preformatted, HRFlowable
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY

        font_name = "Helvetica"
        font_mono = "Courier"
        for aday in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        ):
            if Path(aday).exists():
                try:
                    pdfmetrics.registerFont(TTFont("DejaVu", aday))
                    font_name = "DejaVu"
                    mono = aday.replace("DejaVuSans.ttf", "DejaVuSansMono.ttf")
                    if Path(mono).exists():
                        pdfmetrics.registerFont(TTFont("DejaVuMono", mono))
                        font_mono = "DejaVuMono"
                    break
                except Exception as _e:
                    import sys; print(f'[pdf_arac] uyari: {_e}', file=sys.stderr)

        doc = SimpleDocTemplate(
            str(yol), pagesize=A4,
            rightMargin=1.8*cm, leftMargin=1.8*cm, topMargin=1.6*cm, bottomMargin=1.6*cm,
        )
        styles = getSampleStyleSheet()
        stil_baslik = ParagraphStyle(
            "BTR", parent=styles["Heading1"], fontName=font_name,
            fontSize=18, textColor=HexColor("#1a365d"), alignment=TA_CENTER, spaceAfter=8,
        )
        stil_meta = ParagraphStyle(
            "MTR", parent=styles["Normal"], fontName=font_name,
            fontSize=9, textColor=HexColor("#4a5568"), alignment=TA_CENTER, spaceAfter=14,
        )
        stil_h2 = ParagraphStyle(
            "H2TR", parent=styles["Heading2"], fontName=font_name,
            fontSize=13, textColor=HexColor("#2b6cb0"), spaceBefore=12, spaceAfter=6,
        )
        stil_govde = ParagraphStyle(
            "GTR", parent=styles["Normal"], fontName=font_name,
            fontSize=10.5, leading=14, alignment=TA_JUSTIFY, spaceAfter=6,
        )
        stil_kod = ParagraphStyle(
            "KTR", parent=styles["Code"], fontName=font_mono,
            fontSize=8.5, leading=11, backColor=HexColor("#f7fafc"),
            leftIndent=6, rightIndent=6, spaceAfter=8,
        )

        hikaye = []
        hikaye.append(Paragraph(_temizle(baslik).replace("&", "&amp;"), stil_baslik))
        hikaye.append(Paragraph(
            f"{_temizle(yazar)} · {datetime.now().strftime('%d.%m.%Y %H:%M')}".replace("&", "&amp;"),
            stil_meta,
        ))
        hikaye.append(HRFlowable(width="100%", thickness=1, color=HexColor("#cbd5e0"), spaceAfter=10))

        for blok in _paragraflar(icerik):
            b = blok.strip()
            if not b:
                hikaye.append(Spacer(1, 6))
                continue
            if b.startswith("```"):
                kod = re.sub(r"^```\w*\n?", "", b).rstrip("`").strip()
                # Preformatted özel karakterleri kaçmaz; kısalt
                hikaye.append(Preformatted(kod[:4000], stil_kod))
                continue
            # Bölüm başlığı mı?
            if re.match(r"^(\d+[\.\)]\s+|#{1,3}\s+)", b) or (
                len(b) < 80 and not b.endswith(".") and b[0].isupper()
            ):
                txt = re.sub(r"^#+\s*", "", b)
                hikaye.append(Paragraph(txt.replace("&", "&amp;").replace("<", "&lt;"), stil_h2))
            else:
                txt = b.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                hikaye.append(Paragraph(txt, stil_govde))

        doc.build(hikaye)
        return json.dumps({
            "basarili": True, "dosya": str(yol), "motor": "reportlab",
            "boyut": yol.stat().st_size, "karakter": len(icerik or ""),
        }, ensure_ascii=False)
    except ImportError as e:
        import sys; print(f"[pdf_arac] reportlab yok: {e}", file=sys.stderr)
    except Exception as e:
        import sys; print(f"[pdf_arac] reportlab hata, fpdf denenecek: {e}", file=sys.stderr)

    try:
        from fpdf import FPDF
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        font_ok = False
        for aday in (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/TTF/DejaVuSans.ttf",
        ):
            if Path(aday).exists():
                try:
                    pdf.add_font("DejaVu", "", aday)
                    pdf.set_font("DejaVu", size=14)
                    font_ok = True
                    break
                except Exception as _e:
                    import sys; print(f'[pdf_arac] uyari: {_e}', file=sys.stderr)
        if not font_ok:
            pdf.set_font("Helvetica", size=14)
        pdf.multi_cell(0, 8, _temizle(baslik)[:100], align="C")
        pdf.set_font_size(9)
        pdf.multi_cell(0, 6, f"{_temizle(yazar)} - {datetime.now().strftime('%d.%m.%Y')}", align="C")
        pdf.ln(4)
        pdf.set_font_size(10)
        for blok in _paragraflar(icerik):
            b = blok.strip()
            if not b:
                pdf.ln(3)
                continue
            if b.startswith("```"):
                kod = re.sub(r"^```\w*\n?", "", b).rstrip("`").strip()
                pdf.set_font_size(8)
                pdf.multi_cell(0, 4, kod[:3500])
                pdf.set_font_size(10)
            else:
                pdf.multi_cell(0, 5, b)
                pdf.ln(1)
        pdf.output(str(yol))
        return json.dumps({
            "basarili": True, "dosya": str(yol), "motor": "fpdf2",
            "boyut": yol.stat().st_size, "karakter": len(icerik or ""),
        }, ensure_ascii=False)
    except Exception as e:
        txt_yol = yol.with_suffix(".txt")
        with open(txt_yol, "w", encoding="utf-8") as f:
            f.write(f"{baslik}\n{'='*len(baslik)}\n{yazar}\n\n{icerik or ''}")
        return json.dumps({
            "basarili": False,
            "uyari": f"PDF yazılamadı ({e}). Metin kaydedildi. pip install reportlab",
            "dosya": str(txt_yol),
        }, ensure_ascii=False)
