import sys
from pathlib import Path

import pytest

RAIZ_IMPLEMENTACION = Path(__file__).resolve().parents[1] / "implementacion"
if str(RAIZ_IMPLEMENTACION) not in sys.path:
    sys.path.insert(0, str(RAIZ_IMPLEMENTACION))

from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema


@pytest.fixture
def sistema_memoria():
    sistema = construir_sistema("memoria")
    sistema.traza.silencio = True
    return sistema


@pytest.fixture
def sistema_sqlite():
    sistema = construir_sistema("sqlite")
    sistema.traza.silencio = True
    return sistema


def enviar_http(sistema, metodo: str, ruta: str, cuerpo: dict | None = None, clave: str | None = None):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    return sistema.red.enviar(Solicitud(metodo, ruta, cuerpo or {}, cabeceras))
