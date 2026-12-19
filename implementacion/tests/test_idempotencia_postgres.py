import os
import threading

import psycopg
import pytest
from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema
from adaptadores.basicos import AlmacenCompartido
from adaptadores.repositorio_postgres import (
    AlmacenPostgres,
    RepositorioCalendariosPostgres,
)
from adaptadores.repositorios_memoria import RepositorioCalendariosMemoria


@pytest.fixture
def test_database_url() -> str:
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL no configurada para pruebas de PostgreSQL")
    return url


def _limpiar_tablas_pg(database_url: str) -> None:
    with psycopg.connect(database_url) as con:
        for tabla in ("reservas", "calendarios", "idempotencia", "contadores"):
            existe = con.execute("SELECT to_regclass(%s)", (f"public.{tabla}",)).fetchone()[0]
            if existe:
                con.execute(f"TRUNCATE TABLE {tabla} CASCADE")


@pytest.fixture
def almacen_pg(test_database_url: str) -> AlmacenPostgres:
    almacen = AlmacenPostgres(test_database_url)
    _limpiar_tablas_pg(test_database_url)
    try:
        yield almacen
    finally:
        _limpiar_tablas_pg(test_database_url)
        almacen.cerrar()


def test_siguiente_genera_ids_secuenciales_por_prefijo_entre_instancias(almacen_pg, test_database_url):
    assert almacen_pg.siguiente("R") == "R-001"
    assert almacen_pg.siguiente("R") == "R-002"
    assert almacen_pg.siguiente("G") == "G-001"

    with AlmacenPostgres(test_database_url) as otra_instancia:
        assert otra_instancia.siguiente("R") == "R-003"
        assert otra_instancia.siguiente("G") == "G-002"


def test_siguiente_es_atomico_bajo_concurrencia_multihilo(almacen_pg, test_database_url):
    n_hilos = 6
    largada = threading.Barrier(n_hilos)
    generados = []
    candado = threading.Lock()

    def pedir_id():
        with AlmacenPostgres(test_database_url) as instancia:
            largada.wait()
            nuevo_id = instancia.siguiente("R")
            with candado:
                generados.append(nuevo_id)

    hilos = [threading.Thread(target=pedir_id) for _ in range(n_hilos)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert len(generados) == n_hilos
    assert set(generados) == {f"R-{i:03d}" for i in range(1, n_hilos + 1)}


def test_iniciar_y_completar_persiste_idempotencia_entre_instancias(almacen_pg, test_database_url):
    with AlmacenPostgres(test_database_url) as otra_instancia:
        assert almacen_pg.iniciar("clave-1", "huella-A") == ("nueva", None)
        assert otra_instancia.iniciar("clave-1", "huella-A") == ("en_proceso", None)
        assert otra_instancia.iniciar("clave-1", "huella-DISTINTA") == ("otro_cuerpo", None)

        respuesta_guardada = {"codigo": 201, "cuerpo": {"id": "R-001", "estado": "Activa"}}
        almacen_pg.completar("clave-1", respuesta_guardada)

        assert otra_instancia.iniciar("clave-1", "huella-A") == ("repetida", respuesta_guardada)
        assert otra_instancia.iniciar("clave-1", "huella-DISTINTA") == ("otro_cuerpo", None)


def test_liberar_elimina_clave_y_permite_reintento_limpio(almacen_pg, test_database_url):
    with AlmacenPostgres(test_database_url) as otra_instancia:
        assert almacen_pg.iniciar("clave-err", "huella-X") == ("nueva", None)
        almacen_pg.liberar("clave-err")
        assert otra_instancia.iniciar("clave-err", "huella-X") == ("nueva", None)


def test_iniciar_concurrente_solo_una_instancia_recibe_nueva(almacen_pg, test_database_url):
    largada = threading.Barrier(2)
    estados = []
    candado = threading.Lock()

    def intentar():
        with AlmacenPostgres(test_database_url) as instancia:
            largada.wait()
            estado, _ = instancia.iniciar("clave-race", "huella-R")
            with candado:
                estados.append(estado)

    h1 = threading.Thread(target=intentar)
    h2 = threading.Thread(target=intentar)
    h1.start()
    h2.start()
    h1.join()
    h2.join()

    assert sorted(estados) == ["en_proceso", "nueva"]


def test_construir_sistema_con_postgres_usa_adaptadores_e_idempotencia_en_bd(test_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    _limpiar_tablas_pg(test_database_url)
    s = construir_sistema("postgres")
    try:
        assert isinstance(s.calendarios, RepositorioCalendariosPostgres)
        assert isinstance(s.instancias[0]._almacen, AlmacenPostgres)
        assert s.calendarios._pool is s.instancias[0]._almacen._pool

        cuerpo = {
            "usuario": "U1",
            "recurso": "S-101",
            "fecha": "2027-03-02",
            "inicio": "10:00",
            "duracion_min": 60,
        }
        r1 = s.red.enviar(Solicitud("POST", "/v2/reservas", cuerpo, {"Idempotency-Key": "pg-idem-1"}))
        r2 = s.red.enviar(Solicitud("POST", "/v2/reservas", cuerpo, {"Idempotency-Key": "pg-idem-1"}))
        r3 = s.red.enviar(
            Solicitud(
                "POST",
                "/v2/reservas",
                dict(cuerpo, inicio="11:00"),
                {"Idempotency-Key": "pg-idem-1"},
            )
        )

        assert r1.codigo == 201
        assert r2.codigo == 201
        assert r2.cuerpo["id"] == r1.cuerpo["id"]
        assert r2.cuerpo.get("repetida") is True
        assert r3.codigo == 422
    finally:
        if hasattr(s.calendarios, "cerrar"):
            s.calendarios.cerrar()
        _limpiar_tablas_pg(test_database_url)


def test_construir_sistema_mantiene_memoria_sin_database_url(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    s_mem = construir_sistema()
    assert isinstance(s_mem.calendarios, RepositorioCalendariosMemoria)
    assert isinstance(s_mem.instancias[0]._almacen, AlmacenCompartido)
