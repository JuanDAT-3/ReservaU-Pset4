import os
from dataclasses import dataclass
from datetime import datetime, time

from casos_de_uso.lista_espera import (
    AceptarOferta,
    GestorListaEspera,
    UnirseListaEspera,
    VencerOfertas,
)
from casos_de_uso.pagos import ServicioGarantias
from casos_de_uso.reservas import (
    BuscarEspaciosDisponibles,
    CancelarReserva,
    PagarGarantia,
    ReservarRecurso,
)
from casos_de_uso.servicios import Servicios
from dominio.configuracion import ConfiguracionReglas
from dominio.espacios import (
    Cancha,
    CanchaDivisible,
    Edificio,
    Equipo,
    Piso,
    Proyector,
    Sala,
    Sede,
)
from dominio.eventos import LIBERADA, OCUPADA
from dominio.solicitante import RolAdministrador, RolCapitan, RolEstudiante, Solicitante

from adaptadores.api import ApiReservaU, BalanceadorDeCarga, RedSimulada
from adaptadores.basicos import AlmacenCompartido, RelojSimulado, TrazadorConsola
from adaptadores.cache import CacheDisponibilidadMemoria, InvalidadorCache
from adaptadores.mensajeria import (
    ColaEnMemoria,
    NotificadorCorreoInstitucional,
    NotificadorMensajeTexto,
    PasarelaPagosSimulada,
    TrabajadorNotificaciones,
    TrabajadorPagos,
)
from adaptadores.repositorio_postgres import (
    AlmacenPostgres,
    RepositorioCalendariosPostgres,
    RepositorioGarantiasPostgres,
)
from adaptadores.repositorio_sqlite import RepositorioCalendariosSQLite
from adaptadores.repositorios_memoria import (
    RepositorioCalendariosMemoria,
    RepositorioGarantiasMemoria,
    RepositorioListasMemoria,
    RepositorioSolicitantesMemoria,
)


def construir_campus() -> list[Sede]:
    norte = Sede("N", "Campus Norte", time(6), time(22), "correo")
    biblioteca = Edificio("BIB", "Biblioteca")
    piso1 = Piso("BIB-P1", "Biblioteca - Piso 1")
    piso1.agregar(Sala("S-101", "Sala 101", Proyector("P-101", "Proyector Sala 101")))
    piso1.agregar(Sala("S-102", "Sala 102"))
    piso2 = Piso("BIB-P2", "Biblioteca - Piso 2")
    piso2.agregar(Sala("S-201", "Sala 201"))
    biblioteca.agregar(piso1).agregar(piso2)
    deportes = Edificio("DEP", "Complejo deportivo")
    deportes.agregar(CanchaDivisible("CP", "Cancha principal"))
    deportes.agregar(Cancha("CT", "Cancha de tenis"))
    deportes.agregar(Equipo("E-BAL", "Balones", "balón"))
    norte.agregar(biblioteca).agregar(deportes)
    sur = Sede("S", "Campus Sur", time(7), time(23), "sms")
    sur.agregar(Edificio("DEP-S", "Complejo deportivo Sur").agregar(Cancha("CS1", "Cancha Sur 1")))
    return [norte, sur]


def construir_usuarios() -> list[Solicitante]:
    return [
        Solicitante("U1", "Ana", RolEstudiante(), "ana@usfq.edu.ec"),
        Solicitante("U2", "Bruno", RolEstudiante(), "bruno@usfq.edu.ec"),
        Solicitante("U3", "Carla", RolEstudiante(), "carla@usfq.edu.ec"),
        Solicitante("U4", "Diego", RolEstudiante(), "diego@usfq.edu.ec"),
        Solicitante("U5", "Luis", RolCapitan(), "+593990000005"),
        Solicitante("U6", "Sofía", RolCapitan(), "+593990000006"),
        Solicitante("U7", "Marco", RolAdministrador(), "marco@usfq.edu.ec"),
    ]


@dataclass
class Sistema:
    red: RedSimulada
    balanceador: BalanceadorDeCarga
    instancias: list
    reloj: RelojSimulado
    traza: TrazadorConsola
    calendarios: object
    cache: CacheDisponibilidadMemoria
    cola: ColaEnMemoria
    correo: NotificadorCorreoInstitucional
    sms: NotificadorMensajeTexto
    pasarela: PasarelaPagosSimulada
    trabajador_avisos: TrabajadorNotificaciones
    trabajador_pagos: TrabajadorPagos
    vencer_ofertas: VencerOfertas


def construir_sistema(repositorio: str | None = None) -> Sistema:
    config = ConfiguracionReglas()
    traza = TrazadorConsola()
    reloj = RelojSimulado(datetime(2027, 3, 1, 8, 0))
    modo = repositorio or ("postgres" if os.getenv("DATABASE_URL") else "memoria")
    if modo == "postgres":
        calendarios = RepositorioCalendariosPostgres()
        almacen = AlmacenPostgres(pool=calendarios._pool)
        garantias = RepositorioGarantiasPostgres(pool=calendarios._pool)
    else:
        almacen = AlmacenCompartido()
        calendarios = RepositorioCalendariosSQLite() if modo == "sqlite" else RepositorioCalendariosMemoria()
        garantias = RepositorioGarantiasMemoria()
    cache = CacheDisponibilidadMemoria(reloj, config.ttl_cache_segundos)
    cola = ColaEnMemoria()
    pasarela = PasarelaPagosSimulada()
    servicio_pagos = ServicioGarantias(garantias, pasarela, almacen, reloj, traza)
    s = Servicios(construir_campus(), calendarios, RepositorioListasMemoria(),
                  RepositorioSolicitantesMemoria(construir_usuarios()), cache, cola, reloj, almacen, traza,
                  pagos=servicio_pagos)
    gestor = GestorListaEspera(s)
    invalidador = InvalidadorCache(cache)
    s.observadores = [(LIBERADA, gestor), (OCUPADA, gestor), (OCUPADA, invalidador), (LIBERADA, invalidador)]
    reservar = ReservarRecurso(s)
    casos = {
        "buscar": BuscarEspaciosDisponibles(s),
        "reservar": reservar,
        "pagar": PagarGarantia(s, reservar),
        "cancelar": CancelarReserva(s),
        "unirse": UnirseListaEspera(s),
        "aceptar": AceptarOferta(s, reservar),
        "leer": lambda id_reserva: calendarios.obtener(calendarios.recurso_de(id_reserva)).obtener(id_reserva),
    }
    instancias = [ApiReservaU(f"api-{i}", casos, almacen) for i in (1, 2, 3)]
    balanceador = BalanceadorDeCarga(instancias, traza)
    correo = NotificadorCorreoInstitucional(traza)
    sms = NotificadorMensajeTexto(traza)
    return Sistema(RedSimulada(balanceador), balanceador, instancias, reloj, traza, calendarios, cache, cola, correo, sms,
                   pasarela, TrabajadorNotificaciones(cola, {"N": correo, "S": sms}, traza),
                   TrabajadorPagos(cola, servicio_pagos, traza), VencerOfertas(s))
