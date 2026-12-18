"""Comprobación de salud usada por el HEALTHCHECK de la imagen de la API.

La imagen python:3.12-slim no incluye curl, así que el contenedor consulta
GET /health con la biblioteca estándar. Termina con código 0 si la API
responde 200 con {"estado": "ok"} y con 1 en cualquier otro caso.
"""

import json
import os
import sys
import urllib.error
import urllib.request


def url_salud(puerto: str | None = None) -> str:
    """URL local de /health según la variable PORT del contenedor."""
    return f"http://127.0.0.1:{puerto or os.getenv('PORT', '8000')}/health"


def api_saludable(url: str, timeout: float = 3.0) -> bool:
    """Indica si la API responde 200 con estado "ok" en la URL indicada."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as respuesta:
            if respuesta.status != 200:
                return False
            cuerpo = json.loads(respuesta.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    return isinstance(cuerpo, dict) and cuerpo.get("estado") == "ok"


def main() -> int:
    return 0 if api_saludable(url_salud()) else 1


if __name__ == "__main__":
    sys.exit(main())
