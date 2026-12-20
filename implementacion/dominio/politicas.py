from abc import ABC, abstractmethod
from datetime import datetime, time
from enum import Enum

from dominio.configuracion import ConfiguracionReglas


class EstadoReserva(Enum):
    ACTIVA = "Activa"
    CANCELADA = "Cancelada"
    NO_SHOW = "NoShow"
    ANULADA_POR_ADMIN = "AnuladaPorAdmin"
    DESPLAZADA_POR_PRIORIDAD = "DesplazadaPorPrioridad"


class PoliticaCancelacion(ABC):
    """Strategy: decide en qué estado queda una reserva al cancelarse."""

    nombre = ""

    @abstractmethod
    def determinar_estado(self, inicio: datetime, ahora: datetime) -> EstadoReserva:
        raise NotImplementedError


class PoliticaCancelacionEstudiante(PoliticaCancelacion):
    nombre = "Estudiante (anticiapción de 2 h)"

    def determinar_estado(self, inicio, ahora):
        ventana = ConfiguracionReglas().ventana_cancelacion_estudiante
        return EstadoReserva.NO_SHOW if inicio - ahora < ventana else EstadoReserva.CANCELADA


class PoliticaCancelacionCapitan(PoliticaCancelacion):
    nombre = "Capitán (anticipación dee 24 h)"

    def determinar_estado(self, inicio, ahora):
        ventana = ConfiguracionReglas().ventana_cancelacion_capitan
        return EstadoReserva.NO_SHOW if inicio - ahora < ventana else EstadoReserva.CANCELADA


class PoliticaAnulacionAdministrativa(PoliticaCancelacion):
    nombre = "Anulación administrativa (sin penalidad)"

    def determinar_estado(self, inicio, ahora):
        return EstadoReserva.ANULADA_POR_ADMIN


class ReglaPrioridad(ABC):
    """Strategy: decide si un solicitante tiene prioridad a una hora dada."""

    @abstractmethod
    def tiene_prioridad(self, hora: time) -> bool:
        raise NotImplementedError


class PrioridadAntesDeLas18(ReglaPrioridad):
    def tiene_prioridad(self, hora):
        return hora < ConfiguracionReglas().hora_limite_prioridad


class SinPrioridad(ReglaPrioridad):
    def tiene_prioridad(self, hora):
        return False
