"""Pruebas de entrada FastAPI y endpoint de salud."""

from fixtures_api import cliente as cliente, sistema as sistema


from fastapi.testclient import TestClient
from adaptadores.api import crear_app


def test_health_retorna_estado_entorno_y_sha(cliente):
    respuesta = cliente.get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok", "entorno": "pruebas", "commit": "abc123def456"}


def test_health_lee_variables_de_entorno(monkeypatch, sistema):
    monkeypatch.setenv("ENTORNO", "dev")
    monkeypatch.setenv("COMMIT_SHA", "9876543210")
    with TestClient(crear_app(sistema=sistema)) as client:
        assert client.get("/health").json() == {
            "estado": "ok", "entorno": "dev", "commit": "9876543210",
        }


def test_fastapi_expone_openapi_y_docs(cliente):
    assert cliente.get("/docs").status_code == 200
    openapi = cliente.get("/openapi.json")
    assert openapi.status_code == 200
    rutas = openapi.json()["paths"]
    assert {"/health", "/v1/reservas", "/v2/reservas", "/v2/pagos"} <= set(rutas)


