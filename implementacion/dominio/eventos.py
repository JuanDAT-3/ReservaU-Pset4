from abc import ABC, abstractmethod
from dataclasses import dataclass

from dominio.franja import Franja

OCUPADA = "ocupada"
LIBERADA = "liberada"


@dataclass(frozen=True)
class EventoCalendario:
    tipo: str
    id_recurso: str
    franja: Franja
    parte: str
    id_solicitante: str


class ObservadorCalendario(ABC):
    """Interfaz que implementan quienes escuchan al calendario (Observer)."""

    @abstractmethod
    def notificar(self, evento: EventoCalendario) -> None:
        raise NotImplementedError
