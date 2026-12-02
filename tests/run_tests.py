import importlib, os, sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["SUPER_AGENT_PERMISSION_MODE"] = "full-auto"
fails = total = 0
for modname in ("tests.bugs.test_bug_regressions", "tests.test_2_12", "tests.test_baglanti", "tests.test_entegrasyon", "tests.test_kod_projesi", "tests.test_bos_proje", "tests.test_capacity", "tests.test_maintenance"):
    try:
        mod = importlib.import_module(modname)
    except Exception as e:
        print(f"IMPORT FAIL {modname}: {e}")
        fails += 1
        continue
    for name in sorted(dir(mod)):
        if not name.startswith("test_"):
            continue
        total += 1
        try:
            getattr(mod, name)()
            print(f"OK   {modname}.{name}")
        except Exception as e:
            fails += 1
            print(f"FAIL {modname}.{name}: {e}")
            traceback.print_exc()
print(f"\n{total-fails}/{total} test geçti")
sys.exit(1 if fails else 0)
