from dominio.errores import (
    LimiteDiarioError,
    OfertaNoVigenteError,
    ReglaDeNegocioError,
    SolicitanteSuspendidoError,
)
from dominio.eventos import LIBERADA, OCUPADA, EventoCalendario, ObservadorCalendario
from dominio.franja import Franja
from dominio.lista_espera import ListaEspera

from casos_de_uso.reservas import ReservarRecurso
from casos_de_uso.servicios import Servicios


def ofrecer_al_siguiente(s: Servicios, lista: ListaEspera, ahora) -> None:
    siguiente = lista.ofrecer_siguiente(ahora)
    if siguiente:
        nombre = s.solicitantes.obtener(siguiente.id_solicitante).nombre
        s.traza.paso(f"[Oferta] Se ofrece la franja al siguiente de la fila: {nombre} (vence {siguiente.vence_en:%H:%M})")
        s.avisar(siguiente.id_solicitante, f"Se liberó {lista.franja}: tiene 15 minutos para aceptarla", lista.id_recurso)


def vencer_y_ofrecer(s: Servicios, lista: ListaEspera, ahora) -> bool:
    """Si la oferta vigente ya cumplió 15 minutos, la vence y ofrece al siguiente."""
    oferta = lista.vencer_oferta(ahora)
    if not oferta:
        return False
    nombre = s.solicitantes.obtener(oferta.id_solicitante).nombre
    s.traza.paso(f"[Oferta] La oferta de {nombre} pasa a Vencida (pasaron 15 minutos)")
    s.avisar(oferta.id_solicitante, f"Su oferta para {lista.franja} venció", lista.id_recurso)
    ofrecer_al_siguiente(s, lista, ahora)
    return True


class GestorListaEspera(ObservadorCalendario):
    """Observer de la lista de espera con plazo: escucha 'liberada' para ofrecer y 'ocupada' para cerrar ofertas."""

    def __init__(self, s: Servicios):
        self.s = s

    def notificar(self, evento: EventoCalendario) -> None:
        lista = self.s.listas.obtener(evento.id_recurso, evento.parte, evento.franja)
        ahora = self.s.reloj.ahora()
        if evento.tipo == LIBERADA:
            oferta = lista.ofrecer_siguiente(ahora)
            if oferta:
                self.s.avisar(oferta.id_solicitante, f"Se liberó {evento.franja}: tiene 15 minutos para aceptarla",
                              evento.id_recurso)
        elif evento.tipo == OCUPADA:
            cambio = lista.registrar_ocupacion(evento.id_solicitante, ahora)
            if cambio and cambio[0] == "cerrada":
                self.s.avisar(cambio[1].id_solicitante, f"La franja {evento.franja} ya no está disponible",
                              evento.id_recurso)
        self.s.listas.guardar(lista)


class UnirseListaEspera:
    """CU-6."""

    def __init__(self, s: Servicios):
        self.s = s

    def ejecutar(self, id_usuario: str, id_recurso: str, parte: str, franja: Franja) -> int:
        t = self.s.traza.paso
        solicitante = self.s.solicitantes.obtener(id_usuario)
        t(f"[CU-6] 1. {solicitante.nombre} pide unirse a la lista de espera de {id_recurso} en {franja}")
        t("[CU-6] 2. Se verifica que no esté suspendido")
        if solicitante.esta_suspendido(self.s.reloj.ahora()):
            t("[CU-6] 2a. Está suspendido: se rechaza")
            raise SolicitanteSuspendidoError(f"{solicitante.nombre} está suspendido")
        recurso = self.s.recurso(id_recurso)
        parte = parte or recurso.partes()[0]
        recurso.validar_parte(parte)
        t("[CU-6] 3. Se verifica que la franja esté ocupada")
        if self.s.calendarios.obtener(id_recurso).esta_libre(franja, parte):
            t("[CU-6] 3a. La franja está libre: puede reservarla directamente")
            raise ReglaDeNegocioError("La franja está libre: reserve directamente")
        lista = self.s.listas.obtener(id_recurso, parte, franja)
        t("[CU-6] 4. Se verifica que no esté ya en la lista")
        try:
            posicion = lista.unirse(id_usuario)
        except ReglaDeNegocioError:
            t("[CU-6] 4a. Ya está en la lista: se informa su posición")
            raise
        self.s.listas.guardar(lista)
        t("[CU-6] 5. Se agrega al final de la fila")
        t(f"[CU-6] 6. Posición en la fila: {posicion}")
        return posicion


class AceptarOferta:
    """CU-7. Quien acepta no recibe 'ya no está disponible': el observer reconoce que la ocupó el mismo usuario."""

    def __init__(self, s: Servicios, reservar: ReservarRecurso):
        self.s = s
        self.reservar = reservar

    def ejecutar(self, id_usuario: str, id_recurso: str, parte: str, franja: Franja):
        t = self.s.traza.paso
        ahora = self.s.reloj.ahora()
        nombre = self.s.solicitantes.obtener(id_usuario).nombre
        parte = parte or self.s.recurso(id_recurso).partes()[0]
        t(f"[CU-7] 1. {nombre} acepta la oferta de {id_recurso} en {franja}")
        t("[CU-7] 2. Se verifica que la oferta siga Pendiente")
        lista = self.s.listas.obtener(id_recurso, parte, franja)
        try:
            lista.verificar_aceptacion(id_usuario, ahora)
        except OfertaNoVigenteError:
            t("[CU-7] 2a/2b. La oferta ya no está vigente: se rechaza")
            if vencer_y_ofrecer(self.s, lista, ahora):
                self.s.listas.guardar(lista)
            raise
        try:
            vista = self.reservar.ejecutar(id_usuario, id_recurso, parte, franja, cu="CU-7")
        except LimiteDiarioError:
            t("[CU-7] 3a. Ya tiene 2 reservas en ese recurso ese día: se cierra la oferta y pasa al siguiente")
            lista = self.s.listas.obtener(id_recurso, parte, franja)
            lista.cerrar_oferta_de(id_usuario)
            ofrecer_al_siguiente(self.s, lista, ahora)
            self.s.listas.guardar(lista)
            raise
        if vista.requiere_garantia:
            t("[CU-7] 4. La reserva requiere garantía de $5: se cobra con POST /v2/pagos")
        else:
            t("[CU-7] 4a. No requiere garantía")
        lista = self.s.listas.obtener(id_recurso, parte, franja)
        estado = lista.estado_oferta_de(id_usuario)
        t(f"[CU-7] 5. La oferta queda {estado.value if estado else 'sin oferta'}")
        if vista.requiere_garantia:
            t("[CU-7] 6. La confirmación se encola al pagar la garantía (sin aviso de \"ya no está disponible\")")
        else:
            t("[CU-7] 6. Se encola la confirmación (sin aviso de \"ya no está disponible\")")
            self.s.avisar(id_usuario, f"Reserva {vista.id_reserva} confirmada desde la lista de espera: {franja}", id_recurso)
        return vista


class VencerOfertas:
    """Lo dispara el reloj: cierra las ofertas con 15 minutos cumplidos y ofrece al siguiente."""

    def __init__(self, s: Servicios):
        self.s = s

    def ejecutar(self) -> None:
        ahora = self.s.reloj.ahora()
        for lista in self.s.listas.con_oferta_pendiente():
            if vencer_y_ofrecer(self.s, lista, ahora):
                self.s.listas.guardar(lista)
