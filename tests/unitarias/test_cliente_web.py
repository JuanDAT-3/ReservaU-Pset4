"""Pruebas unitarias adicionales de web/cliente.py y verificación de aislamiento hexagonal."""

import ast
import json
import sys
from pathlib import Path

import httpx
import pytest

RAIZ_WEB = Path(__file__).resolve().parents[2] / "web"
if str(RAIZ_WEB) not in sys.path:
    sys.path.insert(0, str(RAIZ_WEB))

from cliente import (
    ClavesIdempotentes,
    ClienteReservaU,
    FallaDeComunicacion,
    RechazoDeNegocio,
    SolicitudEnProceso,
    crear_cliente,
)


class _ApiMock:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.solicitudes: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.solicitudes.append(request)
        resp = self.respuestas.pop(0) if len(self.respuestas) > 1 else self.respuestas[0]
        if isinstance(resp, Exception):
            raise resp
        return resp

    def cliente(self, **kwargs) -> ClienteReservaU:
        return ClienteReservaU("http://api.test", transporte=httpx.MockTransport(self), **kwargs)


def test_web_no_importa_dominio_ni_casos_de_uso():
    prohibidos = {"dominio", "casos_de_uso"}
    for archivo in (RAIZ_WEB / "cliente.py", RAIZ_WEB / "app.py"):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                for alias in nodo.names:
                    assert alias.name.split(".")[0] not in prohibidos, f"{archivo.name} importa {alias.name}"
            elif isinstance(nodo, ast.ImportFrom) and nodo.module:
                assert nodo.module.split(".")[0] not in prohibidos, f"{archivo.name} importa {nodo.module}"


def test_cliente_web_flujo_v2_buscar_reservar_consultar_pagar_y_cancelar():
    api = _ApiMock(
        httpx.Response(200, json={"libres": ["Sala 101"]}),
        httpx.Response(201, json={"id": "R-001", "estado": "Activa", "garantia": "pendiente: POST /v2/pagos"}),
        httpx.Response(200, json={"id": "R-001", "estado": "Activa"}),
        httpx.Response(201, json={"aprobado": True, "id_garantia": "G-001"}),
        httpx.Response(200, json={"id": "R-001", "estado": "Cancelada"}),
    )
    cli = api.cliente()

    assert cli.buscar("S-101", "2027-03-02", "10:00", 60) == ["Sala 101"]
    assert cli.reservar("U2", "CT", "2027-03-03", "16:00", 60, clave="k-res", parte="completa")["id"] == "R-001"
    assert cli.consultar("R-001")["estado"] == "Activa"
    assert cli.pagar("U2", "R-001", clave="k-pag")["aprobado"] is True
    assert cli.cancelar("U2", "R-001")["estado"] == "Cancelada"

    assert [req.url.path for req in api.solicitudes] == [
        "/v2/disponibilidad",
        "/v2/reservas",
        "/v2/reservas/R-001",
        "/v2/pagos",
        "/v2/reservas/R-001",
    ]
    assert json.loads(api.solicitudes[1].content)["parte"] == "completa"
    assert api.solicitudes[1].headers["Idempotency-Key"] == "k-res"
    assert api.solicitudes[3].headers["Idempotency-Key"] == "k-pag"


def test_cliente_web_reintenta_post_idempotente_ante_503_y_timeout():
    api = _ApiMock(
        httpx.ReadTimeout("timeout"),
        httpx.Response(503, json={"error": "No hay instancias sanas"}),
        httpx.Response(201, json={"id": "R-001", "repetida": True}),
    )
    res = api.cliente(reintentos=2).reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="clave-1")

    assert res["id"] == "R-001"
    assert len(api.solicitudes) == 3
    assert {s.headers["Idempotency-Key"] for s in api.solicitudes} == {"clave-1"}


def test_cliente_web_mapea_409_422_y_en_proceso():
    api_409 = _ApiMock(httpx.Response(409, json={"error": "Sala ocupada"}))
    with pytest.raises(RechazoDeNegocio) as exc:
        api_409.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k1")
    assert exc.value.codigo == 409

    api_proc = _ApiMock(httpx.Response(409, json={"error": "La solicitud con esa clave todavía se está procesando"}))
    with pytest.raises(SolicitudEnProceso):
        api_proc.cliente().reservar("U1", "S-101", "2027-03-02", "10:00", 60, clave="k2")

    api_500 = _ApiMock(httpx.Response(500, json={"error": "Error interno"}))
    with pytest.raises(FallaDeComunicacion):
        api_500.cliente().buscar("S-101", "2027-03-02", "10:00", 60)


def test_claves_idempotentes_y_api_url(monkeypatch):
    estado = {}
    claves = ClavesIdempotentes(estado)
    datos = {"usuario": "U1", "recurso": "S-101"}
    k1 = claves.para("reservar", datos)
    assert claves.para("reservar", dict(datos)) == k1
    claves.asociar("reservar", "R-001")
    claves.descartar_por_resultado("R-001")
    assert claves.para("reservar", datos) != k1

    monkeypatch.setenv("API_URL", "https://reservau-api-dev.onrender.com")
    assert crear_cliente().url_base == "https://reservau-api-dev.onrender.com"
