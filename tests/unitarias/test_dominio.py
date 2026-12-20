from datetime import datetime, time, timedelta

import pytest
from dominio.calendario import CalendarioRecurso
from dominio.configuracion import ConfiguracionReglas
from dominio.errores import (
    GarantiaError,
    HorarioNoPermitidoError,
    LimiteDiarioError,
    OfertaNoVigenteError,
    RecursoBloqueadoError,
    RecursoNoDisponibleError,
    ReglaDeNegocioError,
    ReservaNoActivaError,
    ValorInvalidoError,
)
from dominio.espacios import (
    Cancha,
    CanchaDivisible,
    Edificio,
    Equipo,
    Piso,
    Proyector,
    Sala,
    Sede,
    partes_en_conflicto,
)
from dominio.eventos import LIBERADA, OCUPADA, EventoCalendario, ObservadorCalendario
from dominio.franja import Franja
from dominio.lista_espera import EstadoOferta, ListaEspera
from dominio.notificaciones import Aviso, EstadoAviso
from dominio.pagos import Dinero, EstadoGarantia, Garantia
from dominio.politicas import (
    EstadoReserva,
    PoliticaAnulacionAdministrativa,
    PoliticaCancelacionCapitan,
    PoliticaCancelacionEstudiante,
)
from dominio.reserva import (
    ANULACION,
    ReservaEquipoOficial,
    ReservaRegular,
    ResultadoReserva,
)
from dominio.solicitante import RolAdministrador, RolCapitan, RolEstudiante, Solicitante


def _franja(hora: int = 10, minuto: int = 0, duracion: int = 60, dia: int = 2) -> Franja:
    return Franja(datetime(2027, 3, dia, hora, minuto), duracion)


class _ObservadorPrueba(ObservadorCalendario):
    def __init__(self):
        self.eventos: list[EventoCalendario] = []

    def notificar(self, evento: EventoCalendario) -> None:
        self.eventos.append(evento)


# --- ConfiguracionReglas y Franja -----------------------------------------------------------------------------------


def test_configuracion_reglas_es_singleton_con_valores_esperados():
    c1 = ConfiguracionReglas()
    c2 = ConfiguracionReglas()

    assert c1 is c2
    assert c1.ventana_cancelacion_estudiante == timedelta(hours=2)
    assert c1.ventana_cancelacion_capitan == timedelta(hours=24)
    assert c1.max_reservas_por_dia == 2
    assert c1.minutos_oferta == 15
    assert c1.garantia_centavos == 500


@pytest.mark.parametrize(
    "inicio, duracion",
    [
        ("2027-03-02 10:00", 60),
        (datetime(2027, 3, 2, 10, 15), 60),
        (datetime(2027, 3, 2, 10, 0, 5), 60),
        (datetime(2027, 3, 2, 10, 0), 0),
        (datetime(2027, 3, 2, 10, 0), -30),
        (datetime(2027, 3, 2, 10, 0), 45),
    ],
)
def test_franja_rechaza_valores_invalidos(inicio, duracion):
    with pytest.raises(ValorInvalidoError):
        Franja(inicio, duracion)


def test_franja_solapamiento_y_representacion():
    f1 = _franja(10, 0, 60)
    f2 = _franja(10, 30, 60)
    f3 = _franja(11, 0, 60)

    assert f1.fin == datetime(2027, 3, 2, 11, 0)
    assert f1.se_solapa(f2)
    assert not f1.se_solapa(f3)
    assert str(f1) == "2027-03-02 10:00-11:00"


# --- Espacios (Composite) y partes ---------------------------------------------------------------------------------


def test_arbol_espacios_propaga_sede_y_busca_recursos():
    sede = Sede("N", "Campus Norte", time(6, 0), time(22, 0), "correo")
    bib = Edificio("BIB", "Biblioteca")
    piso = Piso("BIB-P1", "Piso 1")
    proy = Proyector("P-101", "Proyector 101")
    sala = Sala("S-101", "Sala 101", proy)
    eq = Equipo("E-BAL", "Balones", "balón")
    piso.agregar(sala).agregar(eq)
    bib.agregar(piso)
    sede.agregar(bib)

    assert sala.sede is sede
    assert proy.sede is sede
    assert sede.buscar("P-101") is proy
    assert sede.buscar("INEXISTENTE") is None
    assert sede.ids_recursos() == {"S-101", "P-101", "E-BAL"}

    libres = sede.buscar_libres(_franja(10), lambda r: CalendarioRecurso(r))
    assert libres == ["Sala 101", "Proyector 101", "Balones"]


def test_sede_valida_horario_de_apertura_y_cierre():
    sede = Sede("N", "Campus Norte", time(6, 0), time(22, 0), "correo")

    sede.validar_horario(_franja(6, 0, 60))
    sede.validar_horario(_franja(21, 0, 60))

    with pytest.raises(HorarioNoPermitidoError):
        sede.validar_horario(_franja(5, 30, 60))
    with pytest.raises(HorarioNoPermitidoError):
        sede.validar_horario(_franja(21, 30, 60))


def test_validaciones_especificas_de_sala_cancha_y_cancha_divisible():
    sala = Sala("S-101", "Sala 101")
    sala.validar_franja(_franja(10, 0, 30))
    sala.validar_franja(_franja(10, 0, 90))
    with pytest.raises(ValorInvalidoError):
        sala.validar_franja(_franja(10, 0, 120))
    with pytest.raises(ValorInvalidoError):
        sala.validar_parte("A")

    cancha = Cancha("CT", "Cancha de tenis")
    assert cancha.requiere_garantia is True
    cancha.validar_franja(_franja(10, 0, 60))
    with pytest.raises(ValorInvalidoError):
        cancha.validar_franja(_franja(10, 30, 60))

    divisible = CanchaDivisible("CP", "Cancha principal")
    assert divisible.partes() == ["completa", "A", "B"]
    assert divisible.nombre_parte("completa") == "Cancha principal (completa)"
    assert divisible.nombre_parte("A") == "Cancha principal (mitad A)"
    assert partes_en_conflicto("A", "completa")
    assert partes_en_conflicto("completa", "B")
    assert not partes_en_conflicto("A", "B")


# --- Solicitante y Politicas de Cancelacion / Prioridad ------------------------------------------------------------


def test_politica_cancelacion_capitan_exige_24_horas_y_estudiante_2_horas():
    inicio = datetime(2027, 3, 5, 18, 0)
    pol_capitan = PoliticaCancelacionCapitan()
    pol_estudiante = PoliticaCancelacionEstudiante()
    pol_admin = PoliticaAnulacionAdministrativa()

    # Capitan: exactamente 24h antes -> Cancelada; 23h59m antes (o 2h antes, incidente 1) -> NoShow
    assert pol_capitan.determinar_estado(inicio, inicio - timedelta(hours=24)) is EstadoReserva.CANCELADA
    assert pol_capitan.determinar_estado(inicio, inicio - timedelta(hours=23, minutes=59)) is EstadoReserva.NO_SHOW
    assert pol_capitan.determinar_estado(inicio, inicio - timedelta(hours=2)) is EstadoReserva.NO_SHOW

    # Estudiante: 2h antes -> Cancelada; 1h59m antes -> NoShow
    assert pol_estudiante.determinar_estado(inicio, inicio - timedelta(hours=2)) is EstadoReserva.CANCELADA
    assert pol_estudiante.determinar_estado(inicio, inicio - timedelta(hours=1, minutes=59)) is EstadoReserva.NO_SHOW

    # Admin: siempre anulación administrativa sin penalidad
    assert pol_admin.determinar_estado(inicio, inicio) is EstadoReserva.ANULADA_POR_ADMIN


def test_roles_prioridad_y_suspension_por_tres_no_shows_en_el_mes():
    est = Solicitante("U1", "Ana", RolEstudiante(), "ana@usfq.edu.ec")
    cap = Solicitante("U5", "Luis", RolCapitan(), "+593990000005")
    adm = Solicitante("U7", "Marco", RolAdministrador(), "marco@usfq.edu.ec")

    assert est.rol.paga_garantia is True
    assert est.rol.tiene_prioridad(time(10, 0)) is False
    assert cap.rol.paga_garantia is False
    assert cap.rol.tiene_prioridad(time(17, 59)) is True
    assert cap.rol.tiene_prioridad(time(18, 0)) is False
    assert adm.rol.puede_anular is True

    t0 = datetime(2027, 3, 1, 9, 0)
    assert est.registrar_no_show(t0) is False
    assert est.registrar_no_show(t0 + timedelta(days=1)) is False
    assert est.esta_suspendido(t0 + timedelta(days=1)) is False

    # Tercer no-show en el mismo mes suspende 7 dias
    assert est.registrar_no_show(t0 + timedelta(days=2)) is True
    assert est.esta_suspendido(t0 + timedelta(days=8)) is True
    assert est.esta_suspendido(t0 + timedelta(days=9)) is False


# --- Reserva y CalendarioRecurso -----------------------------------------------------------------------------------


def test_calendario_reserva_desplazamiento_por_prioridad_bloqueo_y_serializacion():
    cal = CalendarioRecurso("S-101")
    obs_ocupada = _ObservadorPrueba()
    obs_liberada = _ObservadorPrueba()
    cal.suscribir(OCUPADA, obs_ocupada)
    cal.suscribir(LIBERADA, obs_liberada)

    rol_est = RolEstudiante()
    rol_cap = RolCapitan()

    res_est = rol_est.creador_reserva.crear("R-001", "S-101", "unica", _franja(10), "U1", False)
    assert isinstance(res_est, ReservaRegular)
    cal.reservar(res_est, rol_est)
    cal.publicar_eventos()
    assert len(obs_ocupada.eventos) == 1

    # Capitan desplaza reserva regular antes de las 18:00
    res_cap = rol_cap.creador_reserva.crear("R-002", "S-101", "unica", _franja(10), "U5", True)
    assert isinstance(res_cap, ReservaEquipoOficial)
    assert res_cap.requiere_garantia is False  # capitanes nunca pagan garantia
    desplazadas = cal.reservar(res_cap, rol_cap)
    assert len(desplazadas) == 1
    assert desplazadas[0].estado is EstadoReserva.DESPLAZADA_POR_PRIORIDAD

    # Otro capitan no puede desplazar a un equipo oficial
    res_cap2 = rol_cap.creador_reserva.crear("R-003", "S-101", "unica", _franja(10), "U6", False)
    with pytest.raises(RecursoNoDisponibleError):
        cal.reservar(res_cap2, rol_cap)

    # Bloqueo administrativo impide reservar
    cal.aplicar_bloqueo(_franja(14))
    assert not cal.esta_libre(_franja(14))
    with pytest.raises(RecursoBloqueadoError):
        cal.reservar(rol_est.creador_reserva.crear("R-004", "S-101", "unica", _franja(14), "U1", False), rol_est)

    # Serializacion round-trip conserva reservas y bloqueos
    reconstruido = CalendarioRecurso.desde_dict(cal.a_dict())
    assert reconstruido.obtener("R-002").estado is EstadoReserva.ACTIVA
    assert not reconstruido.esta_libre(_franja(14))

    # Cancelacion y publicacion de evento
    vista = cal.cancelar("R-002", datetime(2027, 3, 1, 9, 0), ANULACION)
    assert vista.estado is EstadoReserva.ANULADA_POR_ADMIN
    cal.publicar_eventos()
    assert len(obs_liberada.eventos) == 1

    with pytest.raises(ReservaNoActivaError):
        cal.cancelar("R-002", datetime(2027, 3, 1, 9, 5))


def test_calendario_protege_limite_de_dos_reservas_por_dia():
    cal = CalendarioRecurso("S-201")
    rol = RolEstudiante()
    for idx, hora in enumerate((8, 10), start=1):
        cal.reservar(rol.creador_reserva.crear(f"R-{idx}", "S-201", "unica", _franja(hora), "U4", False), rol)

    with pytest.raises(LimiteDiarioError):
        cal.reservar(rol.creador_reserva.crear("R-3", "S-201", "unica", _franja(12), "U4", False), rol)
    assert len(cal.reservas_activas()) == 2


# --- ListaEspera y Oferta ------------------------------------------------------------------------------------------


def test_lista_espera_fifo_ofertas_de_15_minutos_y_vencimiento():
    franja = _franja(18)
    lista = ListaEspera("S-102", "unica", franja)
    assert lista.unirse("U2") == 1
    assert lista.unirse("U3") == 2
    with pytest.raises(ReglaDeNegocioError):
        lista.unirse("U2")

    t0 = datetime(2027, 3, 1, 10, 0)
    oferta_u2 = lista.ofrecer_siguiente(t0)
    assert oferta_u2 is not None and oferta_u2.id_solicitante == "U2"
    assert oferta_u2.vence_en == t0 + timedelta(minutes=15)

    # No vence antes de los 15 minutos
    assert lista.vencer_oferta(t0 + timedelta(minutes=14)) is None
    with pytest.raises(OfertaNoVigenteError):
        oferta_u2.vencer(t0 + timedelta(minutes=14))

    # A los 15 minutos exactos vence y pasa a U3
    vencida = lista.vencer_oferta(t0 + timedelta(minutes=15))
    assert vencida is oferta_u2 and vencida.estado is EstadoOferta.VENCIDA
    with pytest.raises(OfertaNoVigenteError):
        lista.verificar_aceptacion("U2", t0 + timedelta(minutes=15))

    oferta_u3 = lista.ofrecer_siguiente(t0 + timedelta(minutes=15))
    assert oferta_u3 is not None and oferta_u3.id_solicitante == "U3"
    lista.verificar_aceptacion("U3", t0 + timedelta(minutes=20))
    cambio = lista.registrar_ocupacion("U3", t0 + timedelta(minutes=20))
    assert cambio == ("aceptada", oferta_u3)
    assert lista.estado_oferta_de("U3") is EstadoOferta.ACEPTADA


def test_oferta_cerrada_cuando_otro_usuario_ocupa_la_franja():
    lista = ListaEspera("S-102", "unica", _franja(18))
    lista.unirse("U2")
    t0 = datetime(2027, 3, 1, 10, 0)
    oferta = lista.ofrecer_siguiente(t0)
    cambio = lista.registrar_ocupacion("U9", t0 + timedelta(minutes=5))
    assert cambio == ("cerrada", oferta)
    assert oferta.estado is EstadoOferta.CERRADA
    with pytest.raises(OfertaNoVigenteError):
        oferta.cerrar()


# --- Pagos y Notificaciones ----------------------------------------------------------------------------------------


def test_dinero_y_garantia_aplican_reembolso_o_retencion_una_sola_vez():
    with pytest.raises(ValorInvalidoError):
        Dinero(-10)
    with pytest.raises(ValorInvalidoError):
        Dinero(500, "US")

    monto = Dinero(500)
    assert str(monto) == "$5.00"
    ahora = datetime(2027, 3, 1, 10, 0)

    g1 = Garantia.cobrada("G-1", "R-1", "U2", monto, "CARGO-1", ahora)
    assert g1.aplicar_resultado(ResultadoReserva.CANCELACION_A_TIEMPO) == "reembolsar"
    g1.confirmar_reembolso("REEMB-1", ahora)
    assert g1.estado is EstadoGarantia.REEMBOLSADA
    with pytest.raises(GarantiaError):
        g1.aplicar_resultado(ResultadoReserva.NO_SHOW)

    g2 = Garantia.cobrada("G-2", "R-2", "U1", monto, "CARGO-2", ahora)
    assert g2.aplicar_resultado(ResultadoReserva.NO_SHOW) == "retener"
    g2.confirmar_retencion()
    assert g2.estado is EstadoGarantia.RETENIDA

    assert ResultadoReserva.desde_estado(EstadoReserva.ANULADA_POR_ADMIN) is ResultadoReserva.ANULACION


def test_aviso_pasa_a_muerto_al_alcanzar_maximo_intentos():
    aviso = Aviso("AV-1", "+593990000006", "S", "Hola")
    assert aviso.registrar_intento(False, 3) is EstadoAviso.PENDIENTE
    assert aviso.registrar_intento(False, 3) is EstadoAviso.PENDIENTE
    assert aviso.registrar_intento(False, 3) is EstadoAviso.MUERTO

    aviso_ok = Aviso("AV-2", "ana@usfq.edu.ec", "N", "Hola")
    assert aviso_ok.registrar_intento(True, 3) is EstadoAviso.ENTREGADO
