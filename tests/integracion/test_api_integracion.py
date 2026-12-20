"""Pruebas de integración de la API REST (/v1/, /v2/, /health) y escenario de caída con dos instancias FastAPI."""

import os
import uuid

import adaptadores.api as modulo_api
import pytest
from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema
from adaptadores.repositorio_postgres import AlmacenPostgres


def test_api_simulada_mapea_errores_y_health(sistema_memoria):
    salud = sistema_memoria.red.enviar(Solicitud("GET", "/health"))
    assert salud.codigo == 200
    assert salud.cuerpo["estado"] == "ok"

    faltante = sistema_memoria.red.enviar(Solicitud("POST", "/v2/reservas", {"usuario": "U1"}))
    assert faltante.codigo == 400

    no_existe = sistema_memoria.red.enviar(Solicitud("GET", "/v2/reservas/R-999999"))
    assert no_existe.codigo == 404

    fuera_horario = sistema_memoria.red.enviar(
        Solicitud(
            "POST",
            "/v2/reservas",
            {"usuario": "U1", "recurso": "S-101", "fecha": "2027-03-02", "inicio": "23:00", "duracion_min": 60},
            {"Idempotency-Key": "int-422"},
        )
    )
    assert fuera_horario.codigo == 422


def _obtener_dependencias_fastapi():
    if not hasattr(modulo_api, "crear_app"):
        pytest.skip("adaptadores.api.crear_app (FastAPI) todavía no está integrado en esta rama")
    testclient = pytest.importorskip("fastapi.testclient")
    return modulo_api.crear_app, testclient.TestClient


def test_fastapi_testclient_health_y_ciclo_v1_v2():
    crear_app, TestClient = _obtener_dependencias_fastapi()
    sistema = construir_sistema("memoria")
    sistema.traza.silencio = True
    app = crear_app(sistema=sistema, entorno="pruebas", commit="sha-prueba-123")

    with TestClient(app) as client:
        salud = client.get("/health")
        assert salud.status_code == 200
        assert salud.json() == {"estado": "ok", "entorno": "pruebas", "commit": "sha-prueba-123"}

        r_v1 = client.post(
            "/v1/reservas",
            json={"usuario": "U4", "recurso": "S-201", "fecha": "2027-05-01", "hora": 10},
        )
        assert r_v1.status_code == 201
        id_v1 = r_v1.json()["id"]

        lectura_v2 = client.get(f"/v2/reservas/{id_v1}")
        assert lectura_v2.status_code == 200
        assert lectura_v2.json()["inicio"] == "10:00"

        cancel = client.request("DELETE", f"/v2/reservas/{id_v1}", json={"usuario": "U4"})
        assert cancel.status_code == 200
        assert cancel.json()["estado"] == "Cancelada"


def test_dos_instancias_fastapi_compartiendo_postgres_no_cobran_dos_veces(monkeypatch):
    """El reintento recupera el resultado de PostgreSQL tras perder la respuesta al cobro."""
    crear_app, TestClient = _obtener_dependencias_fastapi()
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL no está configurada para probar dos instancias FastAPI con PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", url)

    dia_unico = f"2028-{(uuid.uuid4().int % 12) + 1:02d}-{(uuid.uuid4().int % 25) + 1:02d}"
    clave_pago = f"pago-pg-{uuid.uuid4().hex}"
    cabeceras_pago = {"Idempotency-Key": clave_pago}

    sistema_1 = construir_sistema("postgres")
    try:
        sistema_1.traza.silencio = True
        app_1 = crear_app(sistema=sistema_1, entorno="ci", commit="sha-1")
        assert isinstance(app_1.state.almacen, AlmacenPostgres)

        @app_1.middleware("http")
        async def perder_respuesta_del_cobro(solicitud, siguiente):
            respuesta = await siguiente(solicitud)
            if solicitud.url.path == "/v2/pagos":
                assert respuesta.status_code == 201
                raise ConnectionResetError("La primera instancia perdió la respuesta del cobro")
            return respuesta

        with TestClient(app_1) as cliente_1:
            reserva = cliente_1.post(
                "/v2/reservas",
                json={"usuario": "U2", "recurso": "CT", "fecha": dia_unico, "inicio": "10:00", "duracion_min": 60},
                headers={"Idempotency-Key": f"res-{clave_pago}"},
            )
            assert reserva.status_code == 201
            id_reserva = reserva.json()["id"]
            pago = {"id_reserva": id_reserva, "usuario": "U2", "monto_centavos": 500}

            with pytest.raises(ConnectionResetError, match="perdió la respuesta"):
                cliente_1.post("/v2/pagos", json=pago, headers=cabeceras_pago)

            assert sistema_1.pasarela.cargos_de("U2") == 1
            garantia = sistema_1.trabajador_pagos.servicio.garantias.por_reserva(id_reserva)
            assert garantia is not None
    finally:
        sistema_1.calendarios.cerrar()

    sistema_2 = construir_sistema("postgres")
    try:
        sistema_2.traza.silencio = True
        app_2 = crear_app(sistema=sistema_2, entorno="ci", commit="sha-1")
        assert isinstance(app_2.state.almacen, AlmacenPostgres)
        assert app_2.state.almacen is not app_1.state.almacen

        with TestClient(app_2) as cliente_2:
            respuesta = cliente_2.post("/v2/pagos", json=pago, headers=cabeceras_pago)

        assert respuesta.status_code == 201
        assert respuesta.json()["repetida"] is True
        assert respuesta.json()["id_garantia"] == garantia.id_garantia
        assert sistema_2.pasarela.cargos_de("U2") == 0
    finally:
        sistema_2.calendarios.cerrar()
