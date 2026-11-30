"""Uçtan uca entegrasyon — super_agent/orkestrator giriş noktası, sahte LLM, ağsız."""
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_uctan_uca_kitap_run_store_pdf():
    from super_agent.orkestrator import kitabi_calistir
    sonuc = kitabi_calistir("rust hakkında 20 sayfalık kitap yaz, pdf, A5", llm_fn=None)
    assert sonuc.get("run_id"), sonuc
    root = Path(sonuc["root"])
    assert (root / "brief.json").exists()
    assert (root / "graph.json").exists()
    assert sonuc.get("basarili") is True, sonuc
    # drafts + manuscript veya out
    assert (root / "drafts").exists()
    assert list((root / "drafts").glob("*.md")), "draft yok"
    assert sonuc.get("manuscript") or sonuc.get("ciktilar")


def test_resume_kalan_dugumler():
    from super_agent.orkestrator import kitabi_calistir
    from super_agent.run_store import RunStore
    s1 = kitabi_calistir("kısa rapor pdf 5 sayfa", llm_fn=None)
    rid = s1["run_id"]
    rs = RunStore(rid)
    g = rs.graph_oku()
    # bir done'u bekliyora çek (simüle kesinti sonrası kısmi)
    for d in g["dugumler"]:
        if d.get("durum") == "done" and d["id"] not in ("brief",):
            d["durum"] = "bekliyor"
            d["deneme"] = 0
            break
    rs.graph_yaz(g)
    s2 = kitabi_calistir("", run_id=rid, resume=True)
    assert s2.get("run_id") == rid
    assert s2.get("basarili") is True


def test_super_agent_kitap_giris():
    """super_agent() giriş noktası orkestratörü çağırır."""
    from super_agent.main import super_agent
    with patch("super_agent.main.session_mgr") as sm:
        sm.current_session_id = "t"
        sm.get_recent_context.return_value = []
        sm.add_turn = lambda *a, **k: None
        sm.save = lambda: None
        sm.pencere_baslangic_zamani = lambda: 0
        # model_secici vs.
        msg = super_agent("python hakkında 8 sayfalık kitap yaz pdf olarak")
    assert "run" in msg.lower() or "Run" in msg or "basarili" in msg


def test_yaz_kapisi_kritik_bulgu_pdf_yok():
    from super_agent.orkestrator import dugum_calistir_fabrikasi
    from super_agent.run_store import RunStore
    from super_agent.brief import sezgisel_brief
    with tempfile.TemporaryDirectory() as td:
        rs = RunStore("kapı", kok=Path(td) / "kapı")
        brief = sezgisel_brief("kitap")
        fn = dugum_calistir_fabrikasi(rs, brief)
        rs.draft_yaz("b1", "TODO kalan kısım aynı Lorem ipsum")
        d = {"id": "elestir", "tur": "elestir"}
        ok, meta = fn(d)
        assert ok is False
        assert meta.get("kritik", 0) >= 1
