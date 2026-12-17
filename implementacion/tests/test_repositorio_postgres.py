import os
import threading
from datetime import datetime

import psycopg
import pytest

from adaptadores.arranque import construir_campus, construir_usuarios
from adaptadores.basicos import AlmacenCompartido, RelojSimulado, TrazadorConsola
from adaptadores.cache import CacheDisponibilidadMemoria
from adaptadores.mensajeria import ColaEnMemoria
from adaptadores.repositorio_postgres import RepositorioCalendariosPostgres
from adaptadores.repositorio_sqlite import RepositorioCalendariosSQLite
from adaptadores.repositorios_memoria import (
    RepositorioCalendariosMemoria,
    RepositorioListasMemoria,
    RepositorioSolicitantesMemoria,
)
from casos_de_uso.reservas import BuscarEspaciosDisponibles, ReservarRecurso
from casos_de_uso.servicios import Servicios
from dominio.calendario import CalendarioRecurso
from dominio.errores import ConflictoDeVersionError, LimiteDiarioError, RecursoNoDisponibleError
from dominio.franja import Franja
from dominio.politicas import EstadoReserva
from dominio.reserva import ReservaEquipoOficial, ReservaRegular
from dominio.solicitante import RolCapitan, RolEstudiante


@pytest.fixture
def database_url() -> str:
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL no configurada para pruebas de PostgreSQL")
    return url


def _limpiar_tablas(database_url: str) -> None:
    with psycopg.connect(database_url) as con:
        tiene_calendarios = con.execute("SELECT to_regclass('public.calendarios')").fetchone()[0]
        tiene_reservas = con.execute("SELECT to_regclass('public.reservas')").fetchone()[0]
        if tiene_calendarios and tiene_reservas:
            con.execute("TRUNCATE TABLE reservas, calendarios")


@pytest.fixture
def repo_pg(database_url: str) -> RepositorioCalendariosPostgres:
    repo = RepositorioCalendariosPostgres(database_url)
    _limpiar_tablas(database_url)
    repo.lecturas = 0
    repo.conflictos = 0
    yield repo
    _limpiar_tablas(database_url)


def _construir_servicios_con_repo(calendarios) -> Servicios:
    reloj = RelojSimulado(datetime(2027, 3, 1, 8, 0))
    traza = TrazadorConsola()
    traza.silencio = True
    return Servicios(
        sedes=construir_campus(),
        calendarios=calendarios,
        listas=RepositorioListasMemoria(),
        solicitantes=RepositorioSolicitantesMemoria(construir_usuarios()),
        cache=CacheDisponibilidadMemoria(reloj, 30),
        cola=ColaEnMemoria(),
        reloj=reloj,
        ids=AlmacenCompartido(),
        traza=traza,
    )


def test_obtener_recurso_inexistente_devuelve_calendario_vacio_version_cero(repo_pg):
    cal = repo_pg.obtener("S-101")

    assert isinstance(cal, CalendarioRecurso)
    assert cal.id_recurso == "S-101"
    assert cal.version == 0
    assert cal.reservas_activas() == ()
    assert repo_pg.lecturas == 1


def test_guardar_y_obtener_reconstruye_reservas_y_bloqueos_entre_instancias(repo_pg, database_url):
    franja_1 = Franja(datetime(2027, 3, 2, 9, 0), 60)
    franja_2 = Franja(datetime(2027, 3, 2, 11, 0), 60)
    franja_bloqueo = Franja(datetime(2027, 3, 2, 14, 0), 60)

    cal = repo_pg.obtener("S-101")
    cal.reservar(ReservaRegular("R-001", "S-101", "unica", franja_1, "U1", False), RolEstudiante())
    cal.reservar(ReservaEquipoOficial("R-002", "S-101", "unica", franja_2, "U5", False), RolCapitan())
    cal.aplicar_bloqueo(franja_bloqueo)

    repo_pg.guardar(cal)
    assert cal.version == 1

    otra_instancia = RepositorioCalendariosPostgres(database_url)
    recuperado = otra_instancia.obtener("S-101")

    assert recuperado.version == 1
    assert len(recuperado.reservas_activas()) == 2
    r1 = recuperado.obtener("R-001")
    r2 = recuperado.obtener("R-002")
    assert (r1.id_solicitante, r1.tipo, r1.estado) == ("U1", "regular", EstadoReserva.ACTIVA)
    assert (r2.id_solicitante, r2.tipo, r2.estado) == ("U5", "equipo_oficial", EstadoReserva.ACTIVA)
    assert not recuperado.esta_libre(franja_bloqueo)


def test_control_version_optimista_en_insercion_inicial_version_cero(repo_pg):
    cal_a = repo_pg.obtener("S-102")
    cal_b = repo_pg.obtener("S-102")

    cal_a.reservar(
        ReservaRegular("R-A", "S-102", "unica", Franja(datetime(2027, 3, 2, 10, 0), 60), "U1"),
        RolEstudiante(),
    )
    cal_b.reservar(
        ReservaRegular("R-B", "S-102", "unica", Franja(datetime(2027, 3, 2, 12, 0), 60), "U2"),
        RolEstudiante(),
    )

    repo_pg.guardar(cal_a)
    assert cal_a.version == 1

    with pytest.raises(ConflictoDeVersionError):
        repo_pg.guardar(cal_b)

    assert repo_pg.conflictos == 1
    with pytest.raises(KeyError):
        repo_pg.recurso_de("R-B")


def test_control_version_optimista_en_actualizacion_version_mayor_a_cero(repo_pg):
    base = repo_pg.obtener("S-201")
    base.reservar(
        ReservaRegular("R-BASE", "S-201", "unica", Franja(datetime(2027, 3, 2, 8, 0), 60), "U1"),
        RolEstudiante(),
    )
    repo_pg.guardar(base)

    lector_1 = repo_pg.obtener("S-201")
    lector_2 = repo_pg.obtener("S-201")
    assert lector_1.version == 1 and lector_2.version == 1

    lector_1.reservar(
        ReservaRegular("R-L1", "S-201", "unica", Franja(datetime(2027, 3, 2, 10, 0), 60), "U2"),
        RolEstudiante(),
    )
    lector_2.reservar(
        ReservaRegular("R-L2", "S-201", "unica", Franja(datetime(2027, 3, 2, 12, 0), 60), "U3"),
        RolEstudiante(),
    )

    repo_pg.guardar(lector_1)
    assert lector_1.version == 2

    with pytest.raises(ConflictoDeVersionError):
        repo_pg.guardar(lector_2)

    assert repo_pg.conflictos == 1
    actual = repo_pg.obtener("S-201")
    assert actual.version == 2
    assert {r.id_reserva for r in actual.reservas_activas()} == {"R-BASE", "R-L1"}


def test_recurso_de_resuelve_id_recurso_y_lanza_keyerror_si_no_existe(repo_pg):
    cal_sala = repo_pg.obtener("S-101")
    cal_sala.reservar(
        ReservaRegular("R-101", "S-101", "unica", Franja(datetime(2027, 3, 2, 9, 0), 60), "U1"),
        RolEstudiante(),
    )
    repo_pg.guardar(cal_sala)

    cal_tenis = repo_pg.obtener("CT")
    cal_tenis.reservar(
        ReservaRegular("R-TENIS", "CT", "unica", Franja(datetime(2027, 3, 2, 15, 0), 60), "U2", True),
        RolEstudiante(),
    )
    repo_pg.guardar(cal_tenis)

    assert repo_pg.recurso_de("R-101") == "S-101"
    assert repo_pg.recurso_de("R-TENIS") == "CT"

    with pytest.raises(KeyError):
        repo_pg.recurso_de("R-NO-EXISTE")


def test_cancelacion_actualiza_estado_en_postgres_y_libera_franja(repo_pg):
    franja = Franja(datetime(2027, 3, 5, 16, 0), 60)
    cal = repo_pg.obtener("S-101")
    cal.reservar(ReservaRegular("R-CANC", "S-101", "unica", franja, "U1"), RolEstudiante())
    repo_pg.guardar(cal)

    recargado = repo_pg.obtener("S-101")
    recargado.cancelar("R-CANC", datetime(2027, 3, 1, 10, 0))
    repo_pg.guardar(recargado)

    final = repo_pg.obtener("S-101")
    assert final.version == 2
    assert final.obtener("R-CANC").estado is EstadoReserva.CANCELADA
    assert final.esta_libre(franja)
    assert repo_pg.recurso_de("R-CANC") == "S-101"


def test_concurrencia_multihilo_dos_instancias_sobre_misma_franja(repo_pg, database_url):
    instancia_1 = RepositorioCalendariosPostgres(database_url)
    instancia_2 = RepositorioCalendariosPostgres(database_url)
    instancia_1.latencia = 0.03
    instancia_2.latencia = 0.03

    cu_1 = ReservarRecurso(_construir_servicios_con_repo(instancia_1))
    cu_2 = ReservarRecurso(_construir_servicios_con_repo(instancia_2))
    franja = Franja(datetime(2027, 3, 2, 16, 0), 60)

    largada = threading.Barrier(2)
    exitos = []
    errores = []

    def intentar(cu, usuario):
        largada.wait()
        try:
            exitos.append(cu.ejecutar(usuario, "S-102", None, franja))
        except RecursoNoDisponibleError as exc:
            errores.append(exc)

    h1 = threading.Thread(target=intentar, args=(cu_1, "U1"))
    h2 = threading.Thread(target=intentar, args=(cu_2, "U2"))
    h1.start()
    h2.start()
    h1.join()
    h2.join()

    assert len(exitos) == 1
    assert len(errores) == 1
    assert (instancia_1.conflictos + instancia_2.conflictos) >= 1


def test_paridad_limite_diario_entre_memoria_sqlite_y_postgres(repo_pg):
    resultados = {}
    for nombre, repo in (
        ("memoria", RepositorioCalendariosMemoria()),
        ("sqlite", RepositorioCalendariosSQLite()),
        ("postgres", repo_pg),
    ):
        servicios = _construir_servicios_con_repo(repo)
        reservar = ReservarRecurso(servicios)
        buscar = BuscarEspaciosDisponibles(servicios)

        confirmadas = []
        rechazadas = 0
        for hora in (8, 10, 12):
            franja = Franja(datetime(2027, 3, 2, hora, 0), 60)
            try:
                vista = reservar.ejecutar("U4", "S-201", None, franja)
                confirmadas.append((vista.id_recurso, vista.franja.inicio.hour, vista.estado.value))
            except LimiteDiarioError:
                rechazadas += 1

        libre_12 = buscar.ejecutar("S-201", Franja(datetime(2027, 3, 2, 12, 0), 60))
        resultados[nombre] = (confirmadas, rechazadas, libre_12, repo.obtener("S-201").version)

    assert resultados["postgres"] == resultados["memoria"]
    assert resultados["postgres"] == resultados["sqlite"]
    assert resultados["postgres"] == ([("S-201", 8, "Activa"), ("S-201", 10, "Activa")], 1, ["Sala 201"], 2)
