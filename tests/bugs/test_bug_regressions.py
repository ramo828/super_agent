import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch


def test_text_replacement_preserves_cp1254_and_crlf():
    from super_agent import config
    from super_agent.araclar.gelismis import metin_degistir

    with tempfile.TemporaryDirectory() as directory:
        workspace = Path(directory)
        path = workspace / "legacy.txt"
        path.write_bytes("Çağrı\r\nİstanbul\r\n".encode("cp1254"))
        with patch.object(config, "PROJECT_ROOT", workspace), \
                patch.dict(os.environ, {"SUPER_AGENT_WORKSPACE": str(workspace)}):
            result = json.loads(metin_degistir(str(path), "Çağrı", "Çağrıoğlu"))

        assert result["basarili"] is True
        assert path.read_bytes() == "Çağrıoğlu\r\nİstanbul\r\n".encode("cp1254")
