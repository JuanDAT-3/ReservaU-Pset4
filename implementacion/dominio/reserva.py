from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, time
from enum import Enum

from dominio.franja import Franja
from dominio.politicas import (EstadoReserva, PoliticaAnulacionAdministrativa, PoliticaCancelacion,
                               PoliticaCancelacionCapitan, PoliticaCancelacionEstudiante)


class ResultadoReserva(Enum):
    CANCELACION_A_TIEMPO = "CancelacionATiempo"
    ANULACION = "Anulacion"
    NO_SHOW = "NoShow"

    @staticmethod
    def desde_estado(estado: EstadoReserva) -> "ResultadoReserva":
        if estado is EstadoReserva.NO_SHOW:
            return ResultadoReserva.NO_SHOW
        if estado is EstadoReserva.CANCELADA:
            return ResultadoReserva.CANCELACION_A_TIEMPO
        return ResultadoReserva.ANULACION


@dataclass(frozen=True)
class VistaReserva:
    """Copia de solo lectura: lo que el agregado entrega hacia afuera."""

    id_reserva: str
    id_recurso: str
    parte: str
    franja: Franja
    id_solicitante: str
    tipo: str
    estado: EstadoReserva
    requiere_garantia: bool


class Reserva(ABC):
    tipo = ""

    def __init__(self, id_reserva: str, id_recurso: str, parte: str, franja: Franja,
                 id_solicitante: str, requiere_garantia: bool = False,
                 estado: EstadoReserva = EstadoReserva.ACTIVA):
        self.id_reserva = id_reserva
        self.id_recurso = id_recurso
        self.parte = parte
        self.franja = franja
        self.id_solicitante = id_solicitante
        self.requiere_garantia = requiere_garantia
        self.estado = estado

    @property
    @abstractmethod
    def politica(self) -> PoliticaCancelacion:
        raise NotImplementedError

    @property
    def activa(self) -> bool:
        return self.estado is EstadoReserva.ACTIVA

    def procesar_cancelacion(self, ahora: datetime, politica: PoliticaCancelacion = None) -> EstadoReserva:
        self.estado = (politica or self.politica).determinar_estado(self.franja.inicio, ahora)
        return self.estado

    def marcar_desplazada(self) -> None:
        self.estado = EstadoReserva.DESPLAZADA_POR_PRIORIDAD

    @abstractmethod
    def puede_ser_desplazada_por(self, rol, hora: time) -> bool:
        raise NotImplementedError

    def vista(self) -> VistaReserva:
        return VistaReserva(self.id_reserva, self.id_recurso, self.parte, self.franja, self.id_solicitante,
                            self.tipo, self.estado, self.requiere_garantia)


class ReservaRegular(Reserva):
    tipo = "regular"

    @property
    def politica(self):
        return PoliticaCancelacionEstudiante()

    def puede_ser_desplazada_por(self, rol, hora):
        return rol.tiene_prioridad(hora)


class ReservaEquipoOficial(Reserva):
    tipo = "equipo_oficial"

    @property
    def politica(self):
        return PoliticaCancelacionCapitan()

    def puede_ser_desplazada_por(self, rol, hora):
        return False


class CreadorReserva(ABC):
    """Factory Method: Instanciación de reservas"""

    @abstractmethod
    def crear(self, id_reserva, id_recurso, parte, franja, id_solicitante, requiere_garantia) -> Reserva:
        raise NotImplementedError


class CreadorReservaRegular(CreadorReserva):
    def crear(self, id_reserva, id_recurso, parte, franja, id_solicitante, requiere_garantia):
        return ReservaRegular(id_reserva, id_recurso, parte, franja, id_solicitante, requiere_garantia)


class CreadorReservaEquipoOficial(CreadorReserva):
    def crear(self, id_reserva, id_recurso, parte, franja, id_solicitante, requiere_garantia):
        return ReservaEquipoOficial(id_reserva, id_recurso, parte, franja, id_solicitante, False)


TIPOS_RESERVA = {ReservaRegular.tipo: ReservaRegular, ReservaEquipoOficial.tipo: ReservaEquipoOficial}
ANULACION = PoliticaAnulacionAdministrativa()
