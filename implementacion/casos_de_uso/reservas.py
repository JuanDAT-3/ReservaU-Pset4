from casos_de_uso.servicios import Servicios
from dominio.calendario import CalendarioRecurso
from dominio.configuracion import ConfiguracionReglas
from dominio.errores import (ConflictoDeVersionError, HorarioNoPermitidoError, LimiteDiarioError,
                             OperacionNoAutorizadaError, RecursoBloqueadoError, RecursoNoDisponibleError,
                             ReglaDeNegocioError, ReservaNoActivaError, SolicitanteSuspendidoError,
                             ValorInvalidoError)
from dominio.franja import Franja
from dominio.politicas import EstadoReserva
from dominio.reserva import ANULACION, ResultadoReserva, VistaReserva


class BuscarEspaciosDisponibles:
    """CU-5. Cache-aside: primero la caché; si no está, el Composite recorre el árbol."""

    def __init__(self, s: Servicios):
        self.s = s

    def ejecutar(self, id_espacio: str, franja: Franja) -> list[str]:
        t = self.s.traza.paso
        nodo = self.s.recurso(id_espacio)
        t(f"[CU-5] 1. Se busca disponibilidad en '{nodo.nombre}' para {franja}")
        t("[CU-5] 2. La franja es válida")
        clave = f"{id_espacio}|{franja.inicio.isoformat()}|{franja.duracion_min}"
        t("[CU-5] 3. Se busca el resultado en la caché de disponibilidad")
        libres = self.s.cache.obtener(clave)
        if libres is not None:
            t("[CU-5] 3a. Dato vigente en la caché: se usa sin ir al repositorio")
        else:
            t(f"[CU-5] 4. Se recorre el árbol desde '{nodo.nombre}': cada nodo responde buscar_libres (Composite)")
            libres = nodo.buscar_libres(franja, self.s.calendarios.obtener)
            t("[CU-5] 5. Se guarda el resultado en la caché con tiempo de vida")
            self.s.cache.guardar(clave, libres, nodo.ids_recursos())
        if libres:
            t(f"[CU-5] 6. Recursos libres: {', '.join(libres)}")
        else:
            t("[CU-5] 6a. No hay recursos libres: se ofrece unirse a la lista de espera")
        return libres


class ReservarRecurso:
    """CU-1. La decisión se toma con el calendario del repositorio, nunca con la caché (RNF-11)."""

    INTENTOS = 3

    def __init__(self, s: Servicios):
        self.s = s

    def ejecutar(self, id_usuario: str, id_recurso: str, parte: str | None, franja: Franja, cu: str = "CU-1") -> VistaReserva:
        t = self.s.traza.paso
        es_cu1 = cu == "CU-1"
        t1 = t if es_cu1 else (lambda texto: None)
        ahora = self.s.reloj.ahora()
        solicitante = self.s.solicitantes.obtener(id_usuario)
        recurso = self.s.recurso(id_recurso)
        parte = parte or recurso.partes()[0]
        t1(f"[CU-1] 1. {solicitante.nombre} ({solicitante.rol.nombre}) solicita reservar {recurso.nombre_parte(parte)} para {franja}")
        t1("[CU-1] 2. Se verifica que no esté suspendido")
        if solicitante.esta_suspendido(ahora):
            t1("[CU-1] 2a. Solicitante suspendido: se rechaza")
            raise SolicitanteSuspendidoError(f"{solicitante.nombre} está suspendido")
        t1(f"[CU-1] 3. Se valida el horario de {recurso.sede.nombre} y el bloque permitido del recurso")
        try:
            recurso.sede.validar_horario(franja)
        except HorarioNoPermitidoError:
            t1("[CU-1] 3a. Fuera del horario de la sede: se rechaza")
            raise
        try:
            recurso.validar_parte(parte)
            recurso.validar_franja(franja)
        except ValorInvalidoError:
            t1("[CU-1] 3b. La franja o la parte no son válidas para el recurso: se rechaza")
            raise
        requiere = solicitante.rol.paga_garantia and recurso.requiere_garantia
        for intento in range(1, self.INTENTOS + 1):
            calendario = self.s.calendario(id_recurso)
            t1(f"[CU-1] 4. Se verifica la disponibilidad en el calendario de {recurso.nombre} (versión {calendario.version})")
            try:
                calendario.verificar_disponibilidad(franja, parte, solicitante.rol)
            except RecursoBloqueadoError:
                t1("[CU-1] 4a/4b. El recurso está bloqueado (mantenimiento o evento): se rechaza")
                raise
            except RecursoNoDisponibleError:
                if intento > 1:
                    t1("[CU-1] 6a. Otra solicitud confirmó la franja primero: se rechaza")
                elif parte == "completa":
                    t1("[CU-1] 4d. La cancha completa requiere ambas mitades libres: no se reserva ninguna")
                else:
                    t1("[CU-1] 4c. Franja ocupada: se rechaza y se ofrece unirse a la lista de espera")
                raise
            reserva = solicitante.rol.creador_reserva.crear(self.s.ids.siguiente("R"), id_recurso, parte, franja,
                                                            id_usuario, requiere)
            t1(f"[CU-1] 5. Se crea la reserva {reserva.id_reserva} de tipo '{reserva.tipo}'")
            try:
                desplazadas = calendario.reservar(reserva, solicitante.rol)
            except LimiteDiarioError:
                t1(f"[CU-1] 6b. Ya tiene 2 reservas en {recurso.nombre} ese día: el agregado rechaza sin cambiar nada")
                raise
            try:
                self.s.calendarios.guardar(calendario)
            except ConflictoDeVersionError:
                t1("[CU-1] 6. Otro servidor guardó el calendario antes: se recarga y se vuelve a verificar")
                continue
            calendario.publicar_eventos()
            t(f"[{cu}] {'6' if es_cu1 else '3'}. Se registra {reserva.id_reserva} en el calendario (avisa \"ocupada\")")
            for d in desplazadas:
                t1(f"[CU-1] 6c. {d.id_reserva} queda DesplazadaPorPrioridad (sin penalidad)")
                self.s.avisar(d.id_solicitante, f"Su reserva {d.id_reserva} fue desplazada por prioridad", id_recurso)
                if d.requiere_garantia:
                    self.s.cola.publicar("pagos", {"id_reserva": d.id_reserva, "resultado": ResultadoReserva.ANULACION.value})
            if not es_cu1:
                return reserva.vista()
            if requiere:
                t("[CU-1] 7. La reserva requiere garantía de $5: queda a la espera del cobro (POST /v2/pagos)")
            else:
                t("[CU-1] 7a. No se cobra garantía")
                self.confirmar(reserva.vista())
            return reserva.vista()
        raise RecursoNoDisponibleError("No se pudo registrar la reserva por solicitudes simultáneas")

    def confirmar(self, vista: VistaReserva) -> None:
        t = self.s.traza.paso
        t(f"[CU-1] 8. Se confirma la reserva {vista.id_reserva}")
        t("[CU-1] 9. Se encola la notificación por el canal de la sede")
        self.s.avisar(vista.id_solicitante, f"Reserva {vista.id_reserva} confirmada: {vista.franja}", vista.id_recurso)


class PagarGarantia:
    """CU-1, pasos 7 a 9 cuando la reserva requiere garantía. Pagos se llama por su puerto."""

    def __init__(self, s: Servicios, reservar: ReservarRecurso):
        self.s = s
        self.reservar = reservar

    def ejecutar(self, id_reserva: str, id_pagador: str, monto_centavos: int, clave: str) -> dict:
        t = self.s.traza.paso
        id_recurso = self.s.calendarios.recurso_de(id_reserva)
        vista = self.s.calendarios.obtener(id_recurso).obtener(id_reserva)
        if vista.id_solicitante != id_pagador:
            raise OperacionNoAutorizadaError(f"{id_pagador} no es el dueño de {id_reserva}")
        if vista.estado is not EstadoReserva.ACTIVA:
            raise ReservaNoActivaError(f"{id_reserva} está {vista.estado.value}")
        if not vista.requiere_garantia:
            raise ReglaDeNegocioError(f"{id_reserva} no requiere garantía")
        if monto_centavos != ConfiguracionReglas().garantia_centavos:
            raise ValorInvalidoError("La garantía es de 500 centavos")
        t(f"[CU-1] 7. Se cobra la garantía de {id_reserva} con la clave de idempotencia '{clave}'")
        resultado = self.s.pagos.cobrar(id_reserva, id_pagador, monto_centavos, clave)
        if resultado["aprobado"]:
            self.reservar.confirmar(vista)
            return resultado
        t("[CU-1] 7b. La pasarela rechazó el cobro: se anula la reserva y se libera la franja")
        for _ in range(ReservarRecurso.INTENTOS):
            calendario = self.s.calendario(id_recurso)
            calendario.cancelar(id_reserva, self.s.reloj.ahora(), ANULACION)
            try:
                self.s.calendarios.guardar(calendario)
            except ConflictoDeVersionError:
                continue
            calendario.publicar_eventos()
            return resultado
        raise ConflictoDeVersionError(id_recurso)


class CancelarReserva:
    """CU-2. Reservas nunca escribe en la garantía: publica el resultado en la cola de Pagos."""

    def __init__(self, s: Servicios):
        self.s = s

    def ejecutar(self, id_usuario: str, id_reserva: str) -> VistaReserva:
        t = self.s.traza.paso
        ahora = self.s.reloj.ahora()
        solicitante = self.s.solicitantes.obtener(id_usuario)
        id_recurso = self.s.calendarios.recurso_de(id_reserva)
        calendario = self.s.calendario(id_recurso)
        vista = calendario.obtener(id_reserva)
        t(f"[CU-2] 1. {solicitante.nombre} solicita cancelar {id_reserva}")
        t("[CU-2] 2. Se valida que sea el propietario o el administrador")
        es_propietario = vista.id_solicitante == id_usuario
        if not es_propietario and not solicitante.rol.puede_anular:
            t("[CU-2] 2a. No es propietario ni administrador: se rechaza")
            raise OperacionNoAutorizadaError(f"{solicitante.nombre} no puede cancelar {id_reserva}")
        if vista.estado is not EstadoReserva.ACTIVA:
            t("[CU-2] 2b. La reserva no está activa: se rechaza")
            raise ReservaNoActivaError(f"{id_reserva} está {vista.estado.value}")
        politica = None if es_propietario else ANULACION
        nombre_politica = ANULACION.nombre if politica else "la de la reserva"
        t(f"[CU-2] 3. Se obtiene la política de cancelación: {nombre_politica}")
        horas = (vista.franja.inicio - ahora).total_seconds() / 3600
        t(f"[CU-2] 4. Tiempo restante hasta el inicio: {horas:.1f} h")
        for _ in range(ReservarRecurso.INTENTOS):
            cancelada = calendario.cancelar(id_reserva, ahora, politica)
            try:
                self.s.calendarios.guardar(calendario)
                break
            except ConflictoDeVersionError:
                t("[CU-2] 6. Otro servidor guardó el calendario antes: se recarga y se vuelve a aplicar")
                calendario = self.s.calendario(id_recurso)
        else:
            raise ConflictoDeVersionError(id_recurso)
        t(f"[CU-2] 5. Resultado: {cancelada.estado.value}")
        t("[CU-2] 6. Se registra el estado y se libera la franja (el calendario avisa \"liberada\")")
        propietario = self.s.solicitantes.obtener(vista.id_solicitante)
        if cancelada.estado is EstadoReserva.NO_SHOW:
            suspendido = propietario.registrar_no_show(ahora)
            self.s.solicitantes.guardar(propietario)
            t(f"[CU-2] 7. Se registra el no-show de {propietario.nombre} ({propietario.no_shows_del_mes(ahora)} en el mes)")
            if suspendido:
                t(f"[CU-2] 7a. {propietario.nombre} queda suspendido 7 días")
        else:
            t("[CU-2] 7. Sin penalidad")
        calendario.publicar_eventos()
        lista = self.s.listas.obtener(id_recurso, vista.parte, vista.franja)
        oferta = lista.oferta_vigente()
        if oferta:
            nombre = self.s.solicitantes.obtener(oferta.id_solicitante).nombre
            t(f"[CU-2] 8. La lista de espera ofrece la franja a {nombre} (vence {oferta.vence_en:%H:%M})")
        else:
            t("[CU-2] 8a. La lista de espera está vacía: no hay oferta")
        t("[CU-2] 9. La caché de disponibilidad invalidó el dato del recurso")
        if vista.requiere_garantia:
            resultado = ResultadoReserva.desde_estado(cancelada.estado)
            self.s.cola.publicar("pagos", {"id_reserva": id_reserva, "resultado": resultado.value})
            t(f"[CU-2] 10. Se publica en la cola de Pagos: ({id_reserva}, {resultado.value})")
        else:
            t("[CU-2] 10a. La reserva no tiene garantía: no se publica nada para Pagos")
        t("[CU-2] 11. Se encola la notificación del resultado por el canal de la sede")
        self.s.avisar(vista.id_solicitante, f"Su reserva {id_reserva} quedó en estado {cancelada.estado.value}", id_recurso)
        return cancelada
