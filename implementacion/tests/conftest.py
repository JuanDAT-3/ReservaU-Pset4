"""Configuración compartida de las pruebas de implementacion/.

Agrega implementacion/ al sys.path (para ejecutar pytest desde la raíz del
repositorio o desde implementacion/) y define las fixtures de la API HTTP.
"""

import sys
from pathlib import Path

import pytest

RAIZ_IMPLEMENTACION = Path(__file__).resolve().parents[1]
if str(RAIZ_IMPLEMENTACION) not in sys.path:
    sys.path.insert(0, str(RAIZ_IMPLEMENTACION))


@pytest.fixture
def sistema():
    """Sistema ReservaU en memoria y sin trazas, aislado por prueba."""
    from adaptadores.arranque import construir_sistema

    nuevo = construir_sistema("memoria")
    nuevo.traza.silencio = True
    return nuevo


@pytest.fixture
def cliente(sistema):
    """TestClient de FastAPI sobre el sistema en memoria."""
    from adaptadores.api import crear_app
    from fastapi.testclient import TestClient

    app = crear_app(sistema=sistema, entorno="pruebas", commit="abc123def456")
    with TestClient(app) as test_client:
        yield test_client
