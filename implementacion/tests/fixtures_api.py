"""Fixtures exclusivas de las pruebas HTTP de ReservaU.

Se mantienen separadas de conftest.py para no interferir con las
fixtures compartidas que incorpora el PR de pruebas del equipo.
"""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Permite ejecutar pytest tanto desde implementacion/ como desde la raiz.
RAIZ_IMPLEMENTACION = Path(__file__).resolve().parents[1]
if str(RAIZ_IMPLEMENTACION) not in sys.path:
    sys.path.insert(0, str(RAIZ_IMPLEMENTACION))

from adaptadores.api import crear_app
from adaptadores.arranque import construir_sistema


@pytest.fixture
def sistema():
    nuevo = construir_sistema("memoria")
    nuevo.traza.silencio = True
    return nuevo


@pytest.fixture
def cliente(sistema):
    app = crear_app(sistema=sistema, entorno="pruebas", commit="abc123def456")
    with TestClient(app) as test_client:
        yield test_client
