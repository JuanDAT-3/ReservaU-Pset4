from dataclasses import dataclass
from datetime import datetime, timedelta

from dominio.errores import ValorInvalidoError


@dataclass(frozen=True)
class Franja:
    """Value object. Una franja inválida no llega a existir."""

    inicio: datetime
    duracion_min: int

    def __post_init__(self):
        if not isinstance(self.inicio, datetime):
            raise ValorInvalidoError("El inicio de la franja debe ser una fecha y hora")
        if self.inicio.minute not in (0, 30) or self.inicio.second or self.inicio.microsecond:
            raise ValorInvalidoError("La franja debe empezar en punto o a la media hora")
        if not isinstance(self.duracion_min, int) or self.duracion_min <= 0 or self.duracion_min % 30:
            raise ValorInvalidoError("La duración debe ser un múltiplo positivo de 30 minutos")

    @property
    def fin(self) -> datetime:
        return self.inicio + timedelta(minutes=self.duracion_min)

    def se_solapa(self, otra: "Franja") -> bool:
        return self.inicio < otra.fin and otra.inicio < self.fin

    def __str__(self):
        return f"{self.inicio:%Y-%m-%d %H:%M}-{self.fin:%H:%M}"
