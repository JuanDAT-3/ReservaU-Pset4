from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from dominio.errores import GarantiaError, ValorInvalidoError
from dominio.reserva import ResultadoReserva


@dataclass(frozen=True)
class Dinero:
    """Value object inmutable. No existe dinero negativo ni con decimales sueltos."""

    centavos: int
    moneda: str = "USD"

    def __post_init__(self):
        if not isinstance(self.centavos, int) or self.centavos < 0:
            raise ValorInvalidoError("El monto debe ser un entero de centavos no negativo")
        if len(self.moneda) != 3:
            raise ValorInvalidoError("La moneda debe tener código de 3 letras")

    def __str__(self):
        return f"${self.centavos / 100:.2f}"


class EstadoGarantia(Enum):
    COBRADA = "Cobrada"
    REEMBOLSADA = "Reembolsada"
    RETENIDA = "Retenida"


@dataclass(frozen=True)
class Movimiento:
    tipo: str
    monto: Dinero
    fecha: datetime
    referencia: str


@dataclass
class Garantia:
    """Raíz de agregado del contexto Pagos. Guarda solo el id de la reserva, no la reserva."""

    id_garantia: str
    id_reserva: str
    id_pagador: str
    monto: Dinero
    estado: EstadoGarantia
    movimientos: list = field(default_factory=list)

    @classmethod
    def cobrada(cls, id_garantia, id_reserva, id_pagador, monto: Dinero, id_cargo: str, ahora: datetime):
        g = cls(id_garantia, id_reserva, id_pagador, monto, EstadoGarantia.COBRADA)
        g.movimientos.append(Movimiento("cobro", monto, ahora, id_cargo))
        return g

    def aplicar_resultado(self, resultado: ResultadoReserva) -> str:
        """Devuelve 'reembolsar' o 'retener'. Solo una vez, nunca las dos."""
        if self.estado is not EstadoGarantia.COBRADA:
            raise GarantiaError(f"La garantía {self.id_garantia} ya está {self.estado.value}")
        return "retener" if resultado is ResultadoReserva.NO_SHOW else "reembolsar"

    def confirmar_reembolso(self, id_reembolso: str, ahora: datetime) -> None:
        self.estado = EstadoGarantia.REEMBOLSADA
        self.movimientos.append(Movimiento("reembolso", self.monto, ahora, id_reembolso))

    def confirmar_retencion(self) -> None:
        self.estado = EstadoGarantia.RETENIDA
