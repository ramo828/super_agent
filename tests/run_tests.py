import importlib, sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
fails = 0
total = 0
for modname in ("tests.test_2_12", "tests.test_baglanti", "tests.test_entegrasyon"):
    mod = importlib.import_module(modname)
    tests = [(n, getattr(mod, n)) for n in sorted(dir(mod)) if n.startswith("test_")]
    for name, fn in tests:
        total += 1
        try:
            fn()
            print(f"OK   {modname}.{name}")
        except Exception as e:
            fails += 1
            print(f"FAIL {modname}.{name}: {e}")
            traceback.print_exc()
print(f"\n{total-fails}/{total} test geçti")
sys.exit(1 if fails else 0)
