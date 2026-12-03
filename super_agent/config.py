from pathlib import Path
import os

# Merkezi sürüm — her düzenleme turunda artırılır. main.py banner ve README bunu kullanır.
VERSION = "2.24.0"

# Tüm dosya/klasör işlemlerinin kökü (kullanıcı açıkça farklı bir yol vermedikçe)
PROJECT_ROOT = Path.cwd().resolve()

OLLAMA_URL = os.getenv("SUPER_AGENT_OLLAMA_URL", "http://localhost:11434/api/chat")
PLANNER_MODEL = os.getenv("SUPER_AGENT_PLANNER_MODEL", "qwen2.5:7b")
EXECUTOR_MODEL = os.getenv("SUPER_AGENT_EXECUTOR_MODEL", "qwen2.5-coder-agent:latest")
SYNTH_MODEL = os.getenv("SUPER_AGENT_SYNTH_MODEL", "")

# Hata döngüsünde yükseltme; yalnızca yerel olarak kurulu ve RAM/VRAM'e sığan model kullanılır.
PLANNER_ESCALATION = os.getenv("SUPER_AGENT_PLANNER_ESCALATION", "gemma4:12b-it-qat")
EXECUTOR_ESCALATION = os.getenv("SUPER_AGENT_EXECUTOR_ESCALATION", "gemma4:12b-it-qat")
ESCALATION_NUM_CTX = int(os.getenv("SUPER_AGENT_ESCALATION_NUM_CTX", "6144"))
ESCALATION_KEEP_ALIVE = os.getenv("SUPER_AGENT_ESCALATION_KEEP_ALIVE", "2m")
OLLAMA_THINKING = os.getenv("SUPER_AGENT_OLLAMA_THINKING", "1") != "0"
SHOW_THINKING = os.getenv("SUPER_AGENT_SHOW_THINKING")
THINKING_MAX_CHARS = max(600, min(1200, int(os.getenv("SUPER_AGENT_THINKING_MAX_CHARS", "900"))))
MAX_FIX_LOOPS = int(os.getenv("SUPER_AGENT_MAX_FIX_LOOPS", "8"))
ESCALATE_PLANNER_AFTER = int(os.getenv("SUPER_AGENT_ESCALATE_PLANNER_AFTER", "2"))
ESCALATE_EXECUTOR_AFTER = int(os.getenv("SUPER_AGENT_ESCALATE_EXECUTOR_AFTER", "2"))
# Aynı hata bu kadar kez görülürse döngü kesilir; önce uygun ağır model denenir.
AYNI_HATA_LIMITI = int(os.getenv("SUPER_AGENT_AYNI_HATA_LIMITI", "3"))

NO_PROXY = {"http": None, "https": None}
MAX_EXECUTOR_ADIM = 12
SESSIONS_DIR = Path("sessions")
AKTIF_PROJE_DOSYASI = SESSIONS_DIR / "aktif_proje.json"
HARDWARE_PROFILE_FILE = SESSIONS_DIR / "hardware_profile.json"

# --- Komut güvenliği (2.9.0) ---
# sudo/su/pkexec/doas agent tarafından ASLA çalıştırılmaz (parola isteyip kilitlenir, tehlikelidir).
# Eksik paketler kullanıcıya kurulum komutu olarak raporlanır.
ALLOW_SUDO = os.getenv("SUPER_AGENT_ALLOW_SUDO", "0") == "1"
# Eski liste geriye dönük uyumluluk için kalır; asıl denetim tools._komut_tehlikeli_mi içindedir.
DANGEROUS_COMMANDS = ["rm -rf /", "rm -rf /*", "mkfs", "dd if=", ":(){", "shutdown", "reboot", "sudo rm -rf"]
KOMUT_ZAMAN_ASIMI = int(os.getenv("SUPER_AGENT_KOMUT_TIMEOUT", "60"))
# 2.10.0: adım / araç duvar saati (sn)
ADIM_DUVAR_SN = int(os.getenv("SUPER_AGENT_ADIM_DUVAR", "300"))
MAX_SUREC = int(os.getenv("SUPER_AGENT_MAX_SUREC", "8"))

HISTORY_LIMIT = 30
CONTEXT_TURNS = 8
PROJECT_MEMORY_FILE = Path("sessions/project_memory.json")
ENABLE_PROJECT_MEMORY = True

if os.getenv("SUPER_AGENT_TEK_MODEL") == "1":
    PLANNER_MODEL = EXECUTOR_MODEL
    SYNTH_MODEL = ""

# 2.9.0: 6144/2048 -> 8192/4096. Küçük bağlam, sistem prompt'unun başından kırpılmasına ve
# kod dosyalarının ortasında kesilmesine yol açıyordu. llm.ollama_chat gerekirse NUM_CTX_MAKS'a kadar büyütür.
NUM_CTX = int(os.getenv("SUPER_AGENT_NUM_CTX", "8192"))
NUM_CTX_MAKS = int(os.getenv("SUPER_AGENT_NUM_CTX_MAKS", "16384"))
CONTEXT_CHARS_MAX = int(os.getenv("SUPER_AGENT_CONTEXT_CHARS_MAX", str(max(4096, NUM_CTX * 2))))
NUM_PREDICT = int(os.getenv("SUPER_AGENT_NUM_PREDICT", "4096"))
KEEP_ALIVE = os.getenv("SUPER_AGENT_KEEP_ALIVE", "30m")
VISION_MODEL = os.getenv("SUPER_AGENT_VISION_MODEL", "")  # boşsa otomatik seçim
LLM_TIMEOUT = int(os.getenv("SUPER_AGENT_TIMEOUT", "360"))
LLM_DENEME = int(os.getenv("SUPER_AGENT_LLM_DENEME", "2"))
TOOL_SONUC_MAKS = 8000
TOOL_SECIMI = True

# 2.9.0: istek anlama LLM ile (dinamik) yapılır; LLM yoksa sezgisel yedek devreye girer.
DINAMIK_ANLAMA = os.getenv("SUPER_AGENT_DINAMIK_ANLAMA", "1") != "0"
DEBUG = os.getenv("SUPER_AGENT_DEBUG", "0") == "1"

ENABLE_LEARNING = True
KNOWLEDGE_DB = Path("sessions/knowledge.db")
BENCHMARK_FILE = Path("sessions/benchmark_history.json")
MEMORY_CONTEXT_CHARS = 1600
MEMORY_TOP_K = 8
MAX_OLAY_KAYDI = 5000
LLM_OGRENME = False
OGRENME_MODELI = os.getenv("SUPER_AGENT_LEARN_MODEL", EXECUTOR_MODEL)

WEB_TIMEOUT = 25
WEB_MAKS_BAYT = 8_000_000
WEB_USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) SuperAgent/2.20"
DOKUMAN_MAKS_SAYFA = 60
DOKUMAN_MAKS_SURE = 300
EKLENTI_KLASORU = Path(os.getenv(
    "SUPER_AGENT_PLUGIN_DIR", str(Path.home() / ".super_agent" / "plugins")
)).expanduser()
SKILLS_DIR = Path(os.getenv("SUPER_AGENT_SKILLS_DIR", str(Path.home() / ".super_agent" / "skills"))).expanduser()

CLI_RENK = os.getenv("SUPER_AGENT_CLI_RENK", "1") != "0"

# 2.12.0: kalıcı çalışma klasörü
RUNS_DIR = Path(os.getenv("SUPER_AGENT_RUNS_DIR", "runs"))

def get_runs_dir():
    p = Path(os.getenv("SUPER_AGENT_RUNS_DIR", str(RUNS_DIR)))
    p.mkdir(exist_ok=True, parents=True)
    return p

# 2.16: kullanıcı projeleri agent kaynak klasöründen ayrı
# Varsayılan: PROJECT_ROOT (eski davranış). İzolasyon için SUPER_AGENT_WORKSPACE=~/super_agent_projects
WORKSPACE = Path(os.getenv("SUPER_AGENT_WORKSPACE", str(PROJECT_ROOT))).expanduser()


def ensure_runtime_dirs() -> None:
    """Create runtime directories only when the application is explicitly started."""
    for path in (SESSIONS_DIR, RUNS_DIR, WORKSPACE):
        path.mkdir(parents=True, exist_ok=True)
