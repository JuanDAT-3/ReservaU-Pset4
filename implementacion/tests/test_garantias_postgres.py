"""Pruebas TDD de RepositorioGarantiasPostgres y su conexión en arranque.py."""

import os
from contextlib import contextmanager
from datetime import datetime

import psycopg
import pytest
from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema
from adaptadores.repositorio_postgres import (
    RepositorioCalendariosPostgres,
    RepositorioGarantiasPostgres,
)
from adaptadores.repositorios_memoria import RepositorioGarantiasMemoria
from dominio.pagos import Dinero, EstadoGarantia, Garantia
from dominio.reserva import ResultadoReserva
from psycopg.types.json import Jsonb


class _CursorFalso:
    def __init__(self, fila=None):
        self._fila = fila

    def fetchone(self):
        return self._fila


class _ConexionFalsa:
    def __init__(self, filas: dict[str, dict]):
        self._filas = filas

    @contextmanager
    def transaction(self):
        yield

    def execute(self, sql: str, params=None):
        consulta = " ".join(sql.split()).upper()
        if consulta.startswith("CREATE TABLE"):
            return _CursorFalso()
        if consulta.startswith("SELECT DATOS FROM GARANTIAS"):
            id_reserva = params[0]
            datos = self._filas.get(id_reserva)
            return _CursorFalso((datos,) if datos is not None else None)
        if consulta.startswith("INSERT INTO GARANTIAS"):
            id_reserva, _id_garantia, _id_pagador, _estado, datos = params
            payload = datos.obj if isinstance(datos, Jsonb) else datos
            self._filas[id_reserva] = payload
            return _CursorFalso()
        raise AssertionError(f"Consulta inesperada en _ConexionFalsa: {sql}")


class _PoolFalso:
    def __init__(self):
        self.filas: dict[str, dict] = {}
        self.cerrado = False

    @contextmanager
    def connection(self):
        yield _ConexionFalsa(self.filas)

    def close(self):
        self.cerrado = True


@pytest.fixture
def test_database_url() -> str:
    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL no configurada para pruebas de PostgreSQL")
    return url


def _limpiar_tablas_pg(database_url: str) -> None:
    with psycopg.connect(database_url) as con:
        for tabla in ("garantias", "reservas", "calendarios", "idempotencia", "contadores"):
            existe = con.execute("SELECT to_regclass(%s)", (f"public.{tabla}",)).fetchone()[0]
            if existe:
                con.execute(f"TRUNCATE TABLE {tabla} CASCADE")


def test_por_reserva_inexistente_devuelve_none():
    pool = _PoolFalso()
    repo = RepositorioGarantiasPostgres(pool=pool)

    assert repo.por_reserva("R-999") is None


def test_guardar_y_consultar_garantia_cobrada_conserva_dinero_y_movimientos():
    pool = _PoolFalso()
    repo = RepositorioGarantiasPostgres(pool=pool)
    ahora = datetime(2027, 4, 10, 9, 30)
    garantia = Garantia.cobrada("G-001", "R-001", "U2", Dinero(500, "USD"), "CHG-001", ahora)

    repo.guardar(garantia)
    recuperada = repo.por_reserva("R-001")

    assert recuperada is not None
    assert recuperada.id_garantia == "G-001"
    assert recuperada.id_reserva == "R-001"
    assert recuperada.id_pagador == "U2"
    assert recuperada.monto == Dinero(500, "USD")
    assert recuperada.estado is EstadoGarantia.COBRADA
    assert len(recuperada.movimientos) == 1
    assert recuperada.movimientos[0].tipo == "cobro"
    assert recuperada.movimientos[0].fecha == ahora
    assert recuperada.movimientos[0].referencia == "CHG-001"


def test_guardar_actualiza_estado_a_reembolsada_y_conserva_historial():
    pool = _PoolFalso()
    repo = RepositorioGarantiasPostgres(pool=pool)
    t_cobro = datetime(2027, 4, 10, 9, 30)
    t_reembolso = datetime(2027, 4, 10, 12, 0)

    garantia = Garantia.cobrada("G-002", "R-002", "U2", Dinero(500), "CHG-002", t_cobro)
    repo.guardar(garantia)

    assert garantia.aplicar_resultado(ResultadoReserva.CANCELACION_A_TIEMPO) == "reembolsar"
    garantia.confirmar_reembolso("REF-002", t_reembolso)
    repo.guardar(garantia)

    recuperada = repo.por_reserva("R-002")
    assert recuperada is not None
    assert recuperada.estado is EstadoGarantia.REEMBOLSADA
    assert [m.tipo for m in recuperada.movimientos] == ["cobro", "reembolso"]
    assert recuperada.movimientos[1].referencia == "REF-002"
    assert recuperada.movimientos[1].fecha == t_reembolso


def test_guardar_actualiza_estado_a_retenida():
    pool = _PoolFalso()
    repo = RepositorioGarantiasPostgres(pool=pool)
    garantia = Garantia.cobrada("G-003", "R-003", "U2", Dinero(500), "CHG-003", datetime(2027, 4, 10, 10, 0))
    repo.guardar(garantia)

    assert garantia.aplicar_resultado(ResultadoReserva.NO_SHOW) == "retener"
    garantia.confirmar_retencion()
    repo.guardar(garantia)

    recuperada = repo.por_reserva("R-003")
    assert recuperada is not None
    assert recuperada.estado is EstadoGarantia.RETENIDA


def test_cerrar_no_cierra_pool_compartido():
    pool = _PoolFalso()
    with RepositorioGarantiasPostgres(pool=pool) as repo:
        assert repo.por_reserva("R-000") is None
    assert pool.cerrado is False


def test_construir_sistema_sin_database_url_usa_garantias_en_memoria(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    sistema = construir_sistema()
    assert isinstance(sistema.trabajador_pagos.servicio.garantias, RepositorioGarantiasMemoria)


def test_pg_garantia_persiste_entre_instancias_y_actualiza_reembolso(test_database_url):
    _limpiar_tablas_pg(test_database_url)
    try:
        t_cobro = datetime(2027, 5, 1, 9, 0)
        t_reembolso = datetime(2027, 5, 1, 11, 0)
        with RepositorioGarantiasPostgres(test_database_url) as repo_1:
            garantia = Garantia.cobrada("G-101", "R-101", "U2", Dinero(500), "CHG-101", t_cobro)
            repo_1.guardar(garantia)

        with RepositorioGarantiasPostgres(test_database_url) as repo_2:
            recargada = repo_2.por_reserva("R-101")
            assert recargada is not None
            assert recargada.id_garantia == "G-101"
            assert recargada.estado is EstadoGarantia.COBRADA

            recargada.confirmar_reembolso("REF-101", t_reembolso)
            repo_2.guardar(recargada)

        with RepositorioGarantiasPostgres(test_database_url) as repo_3:
            final = repo_3.por_reserva("R-101")
            assert final is not None
            assert final.estado is EstadoGarantia.REEMBOLSADA
            assert len(final.movimientos) == 2
    finally:
        _limpiar_tablas_pg(test_database_url)


def test_pg_construir_sistema_con_postgres_comparte_pool_y_persiste_garantias(test_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    _limpiar_tablas_pg(test_database_url)
    sistema = construir_sistema("postgres")
    try:
        repo_garantias = sistema.trabajador_pagos.servicio.garantias
        assert isinstance(sistema.calendarios, RepositorioCalendariosPostgres)
        assert isinstance(repo_garantias, RepositorioGarantiasPostgres)
        assert repo_garantias._pool is sistema.calendarios._pool

        r_res = sistema.red.enviar(
            Solicitud(
                "POST",
                "/v2/reservas",
                {"usuario": "U2", "recurso": "CT", "fecha": "2027-05-02", "inicio": "10:00", "duracion_min": 60},
                {"Idempotency-Key": "pg-gar-res-1"},
            )
        )
        assert r_res.codigo == 201
        id_reserva = r_res.cuerpo["id"]

        r_pago = sistema.red.enviar(
            Solicitud(
                "POST",
                "/v2/pagos",
                {"id_reserva": id_reserva, "usuario": "U2", "monto_centavos": 500},
                {"Idempotency-Key": "pg-gar-pago-1"},
            )
        )
        assert r_pago.codigo == 201

        with RepositorioGarantiasPostgres(test_database_url) as otra_instancia:
            persistida = otra_instancia.por_reserva(id_reserva)
            assert persistida is not None
            assert persistida.id_garantia == r_pago.cuerpo["id_garantia"]
            assert persistida.estado is EstadoGarantia.COBRADA
    finally:
        if hasattr(sistema.calendarios, "cerrar"):
            sistema.calendarios.cerrar()
        _limpiar_tablas_pg(test_database_url)
