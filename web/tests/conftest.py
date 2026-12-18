import sys
from pathlib import Path

RAIZ_WEB = Path(__file__).resolve().parents[1]
if str(RAIZ_WEB) not in sys.path:
    sys.path.insert(0, str(RAIZ_WEB))
