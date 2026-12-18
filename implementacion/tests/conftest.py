import sys
from pathlib import Path

RAIZ_IMPLEMENTACION = Path(__file__).resolve().parents[1]
if str(RAIZ_IMPLEMENTACION) not in sys.path:
    sys.path.insert(0, str(RAIZ_IMPLEMENTACION))
