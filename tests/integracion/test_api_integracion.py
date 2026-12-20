"""Pruebas de integración de la API REST (/v1/, /v2/, /health) y escenario de caída con dos instancias FastAPI."""

import os
import uuid

import adaptadores.api as modulo_api
import pytest
from adaptadores.api import Solicitud
from adaptadores.arranque import construir_campus, construir_sistema, construir_usuarios
from adaptadores.basicos import AlmacenCompartido, RelojSimulado, TrazadorConsola
from adaptadores.cache import CacheDisponibilidadMemoria
from adaptadores.mensajeria import ColaEnMemoria, PasarelaPagosSimulada
from adaptadores.repositorios_memoria import (
    RepositorioGarantiasMemoria,
    RepositorioListasMemoria,
    RepositorioSolicitantesMemoria,
)
from casos_de_uso.pagos import ServicioGarantias
from casos_de_uso.reservas import BuscarEspaciosDisponibles, CancelarReserva, PagarGarantia, ReservarRecurso
from casos_de_uso.servicios import Servicios
from dominio.configuracion import ConfiguracionReglas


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


def test_dos_instancias_fastapi_compartiendo_postgres_no_cobran_dos_veces():
    """Escenario 10 (PSet 4): dos aplicaciones FastAPI comparten PostgreSQL; el reintento tras caída no cobra doble."""
    from datetime import datetime

    crear_app, TestClient = _obtener_dependencias_fastapi()
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL no está configurada para probar dos instancias FastAPI con PostgreSQL")

    try:
        from adaptadores.repositorio_postgres import RepositorioCalendariosPostgres
    except ImportError:
        pytest.skip("adaptadores.repositorio_postgres todavía no está integrado en esta rama")

    repo_pg = RepositorioCalendariosPostgres(database_url=url)
    try:
        almacen = AlmacenCompartido()
        pasarela = PasarelaPagosSimulada()
        garantias = RepositorioGarantiasMemoria()
        traza = TrazadorConsola()
        traza.silencio = True
        reloj = RelojSimulado(datetime(2027, 6, 1, 8, 0))

        def armar_casos(sufijo_instancia: str):
            pagos = ServicioGarantias(garantias, pasarela, almacen, reloj, traza)
            s = Servicios(
                construir_campus(),
                repo_pg,
                RepositorioListasMemoria(),
                RepositorioSolicitantesMemoria(construir_usuarios()),
                CacheDisponibilidadMemoria(reloj, ConfiguracionReglas().ttl_cache_segundos),
                ColaEnMemoria(),
                reloj,
                almacen,
                traza,
                pagos=pagos,
            )
            reservar = ReservarRecurso(s)
            return {
                "buscar": BuscarEspaciosDisponibles(s),
                "reservar": reservar,
                "pagar": PagarGarantia(s, reservar),
                "cancelar": CancelarReserva(s),
                "leer": lambda id_res: repo_pg.obtener(repo_pg.recurso_de(id_res)).obtener(id_res),
            }

        app_1 = crear_app(casos=armar_casos("api-1"), almacen=almacen, entorno="ci", commit="sha-1")
        app_2 = crear_app(casos=armar_casos("api-2"), almacen=almacen, entorno="ci", commit="sha-1")

        # Fecha única para evitar colisiones entre ejecuciones repetidas contra la misma BD
        dia_unico = f"2028-{(uuid.uuid4().int % 12) + 1:02d}-{(uuid.uuid4().int % 25) + 1:02d}"
        clave_pago = f"pago-pg-{uuid.uuid4().hex[:8]}"

        with TestClient(app_1) as c1, TestClient(app_2) as c2:
            res = c1.post(
                "/v2/reservas",
                json={"usuario": "U2", "recurso": "CT", "fecha": dia_unico, "inicio": "10:00", "duracion_min": 60},
                headers={"Idempotency-Key": f"res-{clave_pago}"},
            )
            assert res.status_code == 201
            id_reserva = res.json()["id"]

            # Instancia 1 procesa el cobro y simulamos que la respuesta se pierde antes de llegar al cliente
            pago_payload = {"id_reserva": id_reserva, "usuario": "U2", "monto_centavos": 500}
            resp_1 = c1.post("/v2/pagos", json=pago_payload, headers={"Idempotency-Key": clave_pago})
            assert resp_1.status_code == 201

            # El cliente reintenta la misma clave contra la Instancia 2
            resp_2 = c2.post("/v2/pagos", json=pago_payload, headers={"Idempotency-Key": clave_pago})
            assert resp_2.status_code == 201
            assert resp_2.json()["id_garantia"] == resp_1.json()["id_garantia"]
            assert pasarela.cargos_de("U2") == 1
    finally:
        repo_pg.cerrar()
