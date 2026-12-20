"""Pruebas de contrato del puerto RepositorioCalendarios contra memoria, SQLite y PostgreSQL."""

import os
import uuid
from datetime import datetime

import pytest
from adaptadores.repositorio_sqlite import RepositorioCalendariosSQLite
from adaptadores.repositorios_memoria import RepositorioCalendariosMemoria
from dominio.errores import ConflictoDeVersionError
from dominio.franja import Franja
from dominio.politicas import EstadoReserva
from dominio.solicitante import RolEstudiante


@pytest.fixture(params=["memoria", "sqlite", "postgres"])
def repositorio_calendarios(request):
    tipo = request.param
    if tipo == "memoria":
        yield RepositorioCalendariosMemoria()
        return

    if tipo == "sqlite":
        yield RepositorioCalendariosSQLite()
        return

    url = os.getenv("TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("TEST_DATABASE_URL no está configurada para ejecutar el contrato contra PostgreSQL")

    try:
        from adaptadores.repositorio_postgres import RepositorioCalendariosPostgres
    except ImportError:
        pytest.skip("adaptadores.repositorio_postgres todavía no está integrado en esta rama")

    repo = RepositorioCalendariosPostgres(database_url=url)
    try:
        yield repo
    finally:
        repo.cerrar()


def _id_unico(prefijo: str) -> str:
    return f"{prefijo}-{uuid.uuid4().hex[:10]}"


def test_contrato_calendario_nuevo_tiene_version_cero(repositorio_calendarios):
    id_rec = _id_unico("S-NEW")
    cal = repositorio_calendarios.obtener(id_rec)

    assert cal.id_recurso == id_rec
    assert cal.version == 0
    assert cal.reservas_activas() == ()


def test_contrato_guardar_incrementa_version_y_persiste_reservas(repositorio_calendarios):
    id_rec = _id_unico("S-OK")
    id_res = _id_unico("R-OK")
    rol = RolEstudiante()

    cal = repositorio_calendarios.obtener(id_rec)
    reserva = rol.creador_reserva.crear(
        id_res,
        id_rec,
        "unica",
        Franja(datetime(2027, 4, 10, 10, 0), 60),
        "U1",
        False,
    )
    cal.reservar(reserva, rol)
    repositorio_calendarios.guardar(cal)

    assert cal.version == 1
    recargado = repositorio_calendarios.obtener(id_rec)
    assert recargado.version == 1
    assert recargado.obtener(id_res).estado is EstadoReserva.ACTIVA
    assert repositorio_calendarios.recurso_de(id_res) == id_rec


def test_contrato_control_de_version_optimista_rechaza_escritura_obsoleta(repositorio_calendarios):
    id_rec = _id_unico("S-CONC")
    id_res_1 = _id_unico("R-C1")
    id_res_2 = _id_unico("R-C2")
    rol = RolEstudiante()

    cal_a = repositorio_calendarios.obtener(id_rec)
    cal_b = repositorio_calendarios.obtener(id_rec)

    cal_a.reservar(
        rol.creador_reserva.crear(id_res_1, id_rec, "unica", Franja(datetime(2027, 4, 11, 10, 0), 60), "U1", False),
        rol,
    )
    repositorio_calendarios.guardar(cal_a)

    cal_b.reservar(
        rol.creador_reserva.crear(id_res_2, id_rec, "unica", Franja(datetime(2027, 4, 11, 12, 0), 60), "U2", False),
        rol,
    )
    with pytest.raises(ConflictoDeVersionError):
        repositorio_calendarios.guardar(cal_b)

    final = repositorio_calendarios.obtener(id_rec)
    assert len(final.reservas_activas()) == 1
    assert final.reservas_activas()[0].id_reserva == id_res_1


def test_contrato_recurso_de_reserva_inexistente_lanza_keyerror(repositorio_calendarios):
    with pytest.raises(KeyError):
        repositorio_calendarios.recurso_de(_id_unico("R-NO-EXISTE"))


def test_contrato_actualizacion_conserva_cancelacion_y_partes(repositorio_calendarios):
    id_rec = _id_unico("CP-PARTE")
    id_res = _id_unico("R-PARTE")
    rol = RolEstudiante()

    cal = repositorio_calendarios.obtener(id_rec)
    cal.reservar(
        rol.creador_reserva.crear(id_res, id_rec, "A", Franja(datetime(2027, 4, 12, 10, 0), 60), "U2", True),
        rol,
    )
    repositorio_calendarios.guardar(cal)

    cal2 = repositorio_calendarios.obtener(id_rec)
    cal2.cancelar(id_res, datetime(2027, 4, 10, 9, 0))
    repositorio_calendarios.guardar(cal2)

    final = repositorio_calendarios.obtener(id_rec)
    assert final.version == 2
    assert final.obtener(id_res).parte == "A"
    assert final.obtener(id_res).estado is EstadoReserva.CANCELADA
