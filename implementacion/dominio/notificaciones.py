from dataclasses import dataclass
from enum import Enum


class EstadoAviso(Enum):
    PENDIENTE = "Pendiente"
    ENTREGADO = "Entregado"
    MUERTO = "Muerto"


@dataclass
class Aviso:
    """Raíz de agregado del contexto Notificaciones. Máximo de intentos y luego cola de mensajes muertos."""

    id_aviso: str
    destinatario: str
    sede: str
    contenido: str
    intentos: int = 0
    estado: EstadoAviso = EstadoAviso.PENDIENTE

    def registrar_intento(self, exito: bool, maximo: int) -> EstadoAviso:
        self.intentos += 1
        if exito:
            self.estado = EstadoAviso.ENTREGADO
        elif self.intentos >= maximo:
            self.estado = EstadoAviso.MUERTO
        return self.estado
