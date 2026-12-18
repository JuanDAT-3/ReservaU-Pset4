"""Dependencias aisladas para probar la API HTTP."""

import pytest
from fastapi.testclient import TestClient

from adaptadores.api import crear_app
from adaptadores.arranque import construir_sistema


@pytest.fixture
def sistema():
    nuevo = construir_sistema("memoria")
    nuevo.traza.silencio = True
    return nuevo


@pytest.fixture
def cliente(sistema):
    aplicacion = crear_app(sistema=sistema, entorno="pruebas", commit="abc123def456")
    with TestClient(aplicacion) as test_client:
        yield test_client
