from datetime import datetime, timedelta

import pytest
from adaptadores.arranque import construir_campus, construir_usuarios
from adaptadores.basicos import AlmacenCompartido, RelojSimulado, TrazadorConsola
from adaptadores.cache import CacheDisponibilidadMemoria, InvalidadorCache
from adaptadores.mensajeria import ColaEnMemoria, PasarelaPagosSimulada
from adaptadores.repositorios_memoria import (
    RepositorioCalendariosMemoria,
    RepositorioGarantiasMemoria,
    RepositorioListasMemoria,
    RepositorioSolicitantesMemoria,
)
from casos_de_uso.lista_espera import AceptarOferta, GestorListaEspera, UnirseListaEspera, VencerOfertas
from casos_de_uso.pagos import ServicioGarantias
from casos_de_uso.reservas import BuscarEspaciosDisponibles, CancelarReserva, PagarGarantia, ReservarRecurso
from casos_de_uso.servicios import Servicios
from dominio.configuracion import ConfiguracionReglas
from dominio.errores import (
    ConflictoDeVersionError,
    HorarioNoPermitidoError,
    LimiteDiarioError,
    OfertaNoVigenteError,
    OperacionNoAutorizadaError,
    RecursoBloqueadoError,
    RecursoNoDisponibleError,
    ReglaDeNegocioError,
    ReservaNoActivaError,
    SolicitanteSuspendidoError,
    ValorInvalidoError,
)
from dominio.eventos import LIBERADA, OCUPADA
from dominio.franja import Franja
from dominio.politicas import EstadoReserva


def _armar_servicios(ahora: datetime | None = None):
    reloj = RelojSimulado(ahora or datetime(2027, 3, 1, 8, 0))
    traza = TrazadorConsola()
    traza.silencio = True
    almacen = AlmacenCompartido()
    calendarios = RepositorioCalendariosMemoria()
    listas = RepositorioListasMemoria()
    solicitantes = RepositorioSolicitantesMemoria(construir_usuarios())
    cache = CacheDisponibilidadMemoria(reloj, ConfiguracionReglas().ttl_cache_segundos)
    cola = ColaEnMemoria()
    pasarela = PasarelaPagosSimulada()
    garantias = RepositorioGarantiasMemoria()
    pagos = ServicioGarantias(garantias, pasarela, almacen, reloj, traza)
    s = Servicios(
        construir_campus(),
        calendarios,
        listas,
        solicitantes,
        cache,
        cola,
        reloj,
        almacen,
        traza,
        pagos=pagos,
    )
    gestor = GestorListaEspera(s)
    invalidador = InvalidadorCache(cache)
    s.observadores = [(LIBERADA, gestor), (OCUPADA, gestor), (OCUPADA, invalidador), (LIBERADA, invalidador)]
    return s, pasarela, garantias


def _franja(dia: int = 2, hora: int = 10, duracion: int = 60) -> Franja:
    return Franja(datetime(2027, 3, dia, hora, 0), duracion)


# --- BuscarEspaciosDisponibles y ReservarRecurso ---------------------------------------------------------------------


def test_buscar_espacios_usa_cache_y_se_invalida_al_reservar():
    s, _, _ = _armar_servicios()
    buscar = BuscarEspaciosDisponibles(s)
    reservar = ReservarRecurso(s)
    franja = _franja(2, 18)

    libres_1 = buscar.ejecutar("BIB", franja)
    assert "Sala 101" in libres_1
    assert s.cache.fallos == 1 and s.cache.aciertos == 0

    libres_2 = buscar.ejecutar("BIB", franja)
    assert libres_2 == libres_1
    assert s.cache.aciertos == 1

    # Reservar invalida la cache por evento OCUPADA
    reservar.ejecutar("U1", "S-101", None, franja)
    libres_3 = buscar.ejecutar("BIB", franja)
    assert "Sala 101" not in libres_3
    assert s.cache.fallos == 2


def test_reservar_recurso_valida_suspension_horario_y_bloqueos():
    s, _, _ = _armar_servicios()
    reservar = ReservarRecurso(s)

    # Fuera de horario de Campus Norte (cierre 22:00)
    with pytest.raises(HorarioNoPermitidoError):
        reservar.ejecutar("U1", "S-101", None, _franja(2, 22))

    # Parte invalida o duracion invalida
    with pytest.raises(ValorInvalidoError):
        reservar.ejecutar("U1", "S-101", "A", _franja(2, 10))
    with pytest.raises(ValorInvalidoError):
        reservar.ejecutar("U1", "S-101", None, _franja(2, 10, duracion=120))

    # Solicitante suspendido
    ana = s.solicitantes.obtener("U1")
    for i in range(3):
        ana.registrar_no_show(s.reloj.ahora() + timedelta(minutes=i))
    with pytest.raises(SolicitanteSuspendidoError):
        reservar.ejecutar("U1", "S-101", None, _franja(2, 10))

    # Recurso bloqueado
    cal = s.calendario("S-102")
    cal.aplicar_bloqueo(_franja(2, 14))
    s.calendarios.guardar(cal)
    with pytest.raises(RecursoBloqueadoError):
        reservar.ejecutar("U2", "S-102", None, _franja(2, 14))


def test_reservar_recurso_desplaza_por_prioridad_y_reintenta_conflicto_de_version():
    s, pasarela, _ = _armar_servicios()
    reservar = ReservarRecurso(s)
    pagar = PagarGarantia(s, reservar)

    # Bruno (estudiante) reserva Cancha de tenis antes de las 18:00 y paga garantia
    r_bruno = reservar.ejecutar("U2", "CT", None, _franja(3, 16))
    pagar.ejecutar(r_bruno.id_reserva, "U2", 500, "pago-u2-ct")
    assert pasarela.cargos_de("U2") == 1

    # Luis (capitan) tiene prioridad antes de las 18:00: desplaza la reserva y encola reembolso
    r_luis = reservar.ejecutar("U5", "CT", None, _franja(3, 16))
    assert r_luis.estado is EstadoReserva.ACTIVA
    assert s.calendarios.obtener("CT").obtener(r_bruno.id_reserva).estado is EstadoReserva.DESPLAZADA_POR_PRIORIDAD
    assert s.cola.pendientes("pagos") == 1

    # Doble fallo por ConflictoDeVersionError seguido de exito en intento 3, y luego agotamiento tras 3 intentos
    original_guardar = s.calendarios.guardar
    llamadas = {"n": 0}

    def guardar_con_conflicto(cal):
        llamadas["n"] += 1
        if llamadas["n"] < 3:
            raise ConflictoDeVersionError(cal.id_recurso)
        original_guardar(cal)

    s.calendarios.guardar = guardar_con_conflicto
    r_ok = reservar.ejecutar("U2", "S-101", None, _franja(3, 10))
    assert r_ok.estado is EstadoReserva.ACTIVA

    s.calendarios.guardar = lambda cal: (_ for _ in ()).throw(ConflictoDeVersionError(cal.id_recurso))
    with pytest.raises(RecursoNoDisponibleError):
        reservar.ejecutar("U2", "S-101", None, _franja(3, 12))


# --- PagarGarantia y ServicioGarantias ------------------------------------------------------------------------------


def test_pagar_garantia_valida_dueno_monto_y_rechazo_de_tarjeta():
    s, pasarela, garantias = _armar_servicios()
    reservar = ReservarRecurso(s)
    pagar = PagarGarantia(s, reservar)

    r_sala = reservar.ejecutar("U1", "S-101", None, _franja(2, 10))
    with pytest.raises(ReglaDeNegocioError):
        pagar.ejecutar(r_sala.id_reserva, "U1", 500, "k-sala")

    r_ct = reservar.ejecutar("U2", "CT", None, _franja(3, 10))
    with pytest.raises(OperacionNoAutorizadaError):
        pagar.ejecutar(r_ct.id_reserva, "U1", 500, "k-ajeno")
    with pytest.raises(ValorInvalidoError):
        pagar.ejecutar(r_ct.id_reserva, "U2", 300, "k-monto")

    # Tarjeta rechazada anula la reserva y libera la franja
    pasarela.tarjetas_rechazadas.add("U2")
    res = pagar.ejecutar(r_ct.id_reserva, "U2", 500, "k-rechazo")
    assert res == {"aprobado": False, "motivo": "tarjeta rechazada"}
    assert s.calendarios.obtener("CT").esta_libre(_franja(3, 10))
    assert garantias.por_reserva(r_ct.id_reserva) is None

    # Segunda llamada de cobro ya pagado devuelve la garantia existente sin volver a cobrar
    pasarela.tarjetas_rechazadas.clear()
    r_ct2 = reservar.ejecutar("U2", "CT", None, _franja(3, 12))
    primero = pagar.ejecutar(r_ct2.id_reserva, "U2", 500, "k-ok-1")
    segundo = s.pagos.cobrar(r_ct2.id_reserva, "U2", 500, "k-ok-2")
    assert primero == segundo
    assert pasarela.cargos_de("U2") == 1


# --- CancelarReserva: ventanas de Capitan (24h) vs Estudiante (2h) -------------------------------------------------


def test_cancelar_reserva_respeta_ventana_de_24h_para_capitan_y_2h_para_estudiante():
    # Inicio de la reserva: 2027-03-05 18:00
    s, _, _ = _armar_servicios(datetime(2027, 3, 4, 10, 0))
    reservar = ReservarRecurso(s)
    cancelar = CancelarReserva(s)
    franja = _franja(5, 18)

    # Capitan reserva la Sala 101 para las 18:00 del 5 de marzo
    r_cap = reservar.ejecutar("U5", "S-101", None, franja)
    # Estudiante reserva la Sala 102 para las 18:00 del 5 de marzo
    r_est = reservar.ejecutar("U1", "S-102", None, franja)

    # Avanzar el reloj a las 15:00 del 5 de marzo (faltan 3 horas: >= 2h para estudiante, < 24h para capitan)
    s.reloj._ahora = datetime(2027, 3, 5, 15, 0)

    vista_est = cancelar.ejecutar("U1", r_est.id_reserva)
    assert vista_est.estado is EstadoReserva.CANCELADA

    vista_cap = cancelar.ejecutar("U5", r_cap.id_reserva)
    assert vista_cap.estado is EstadoReserva.NO_SHOW
    assert s.solicitantes.obtener("U5").no_shows_del_mes(s.reloj.ahora()) == 1


def test_cancelar_reserva_autorizacion_admin_y_rechazo_ya_cancelada():
    s, _, _ = _armar_servicios(datetime(2027, 3, 1, 8, 0))
    reservar = ReservarRecurso(s)
    cancelar = CancelarReserva(s)
    r = reservar.ejecutar("U1", "S-101", None, _franja(2, 10))

    with pytest.raises(OperacionNoAutorizadaError):
        cancelar.ejecutar("U2", r.id_reserva)

    # Administrador (U7) puede anular sin penalidad
    anulada = cancelar.ejecutar("U7", r.id_reserva)
    assert anulada.estado is EstadoReserva.ANULADA_POR_ADMIN

    with pytest.raises(ReservaNoActivaError):
        cancelar.ejecutar("U1", r.id_reserva)


# --- Lista de espera y reloj simulado ------------------------------------------------------------------------------


def test_lista_espera_flujo_completo_con_reloj_simulado_y_limite_diario():
    s, _, _ = _armar_servicios(datetime(2027, 3, 1, 8, 0))
    reservar = ReservarRecurso(s)
    cancelar = CancelarReserva(s)
    unirse = UnirseListaEspera(s)
    aceptar = AceptarOferta(s, reservar)
    vencer = VencerOfertas(s)

    franja = _franja(2, 18)

    # No se puede unir a la lista si la franja esta libre
    with pytest.raises(ReglaDeNegocioError):
        unirse.ejecutar("U2", "S-102", None, franja)

    r_ana = reservar.ejecutar("U1", "S-102", None, franja)
    assert unirse.ejecutar("U2", "S-102", None, franja) == 1
    assert unirse.ejecutar("U3", "S-102", None, franja) == 2

    # Diego ya tiene 2 reservas en S-102 ese dia y tambien esta en la fila de 3ro
    reservar.ejecutar("U4", "S-102", None, _franja(2, 8))
    reservar.ejecutar("U4", "S-102", None, _franja(2, 10))
    assert unirse.ejecutar("U4", "S-102", None, franja) == 3

    # Ana cancela -> oferta para Bruno (U2)
    cancelar.ejecutar("U1", r_ana.id_reserva)

    # Pasan 15 minutos -> vence oferta de Bruno y pasa a Carla (U3)
    s.reloj.avanzar(minutos=15)
    vencer.ejecutar()
    with pytest.raises(OfertaNoVigenteError):
        aceptar.ejecutar("U2", "S-102", None, franja)

    # Carla acepta dentro de los 15 minutos
    vista_carla = aceptar.ejecutar("U3", "S-102", None, franja)
    assert vista_carla.estado is EstadoReserva.ACTIVA

    # Si Carla vuelve a cancelar y le toca a Diego (que ya tiene 2 reservas ese dia),
    # al intentar aceptar se cierra su oferta con LimiteDiarioError
    cancelar.ejecutar("U3", vista_carla.id_reserva)
    with pytest.raises(LimiteDiarioError):
        aceptar.ejecutar("U4", "S-102", None, franja)
