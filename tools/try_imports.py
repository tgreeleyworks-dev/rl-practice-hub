"""Import each module named on the command line and report version or failure (used by install checks)."""
import importlib
import sys
import warnings

warnings.filterwarnings("ignore")
for name in sys.argv[1].split(","):
    try:
        mod = importlib.import_module(name)
        print(f"  ok    {name} {getattr(mod, '__version__', '')}")
    except Exception as e:  # noqa: BLE001 - we want every failure reported
        print(f"  FAIL  {name}: {type(e).__name__}: {str(e)[:150]}")
