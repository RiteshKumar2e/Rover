import sys
from pathlib import Path

# Make the sibling deployment-engine package importable in local development.
_engine = Path(__file__).resolve().parents[2] / "deployment-engine"
if _engine.is_dir() and str(_engine) not in sys.path:
    sys.path.insert(0, str(_engine))
