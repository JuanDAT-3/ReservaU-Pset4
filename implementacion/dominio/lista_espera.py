from datetime import datetime, timedelta
from enum import Enum

from dominio.configuracion import ConfiguracionReglas
from dominio.errores import OfertaNoVigenteError, ReglaDeNegocioError
from dominio.franja import Franja


class EstadoOferta(Enum):
    PENDIENTE = "Pendiente"
    ACEPTADA = "Aceptada"
    VENCIDA = "Vencida"
    CERRADA = "Cerrada"


class Oferta:
    """Entidad interna de ListaEspera. Solo cambia desde Pendiente; los otros estados son finales."""

    def __init__(self, id_solicitante: str, creada_en: datetime):
        self.id_solicitante = id_solicitante
        self.creada_en = creada_en
        self.vence_en = creada_en + timedelta(minutes=ConfiguracionReglas().minutos_oferta)
        self.estado = EstadoOferta.PENDIENTE

    def _pasar_a(self, nuevo: EstadoOferta) -> None:
        if self.estado is not EstadoOferta.PENDIENTE:
            raise OfertaNoVigenteError(f"La oferta ya está {self.estado.value} y no puede cambiar")
        self.estado = nuevo

    def aceptar(self, ahora: datetime) -> None:
        if ahora >= self.vence_en:
            raise OfertaNoVigenteError("La oferta ya venció")
        self._pasar_a(EstadoOferta.ACEPTADA)

    def vencer(self, ahora: datetime) -> None:
        if ahora < self.vence_en:
            raise OfertaNoVigenteError("La oferta todavía no vence")
        self._pasar_a(EstadoOferta.VENCIDA)

    def cerrar(self) -> None:
        self._pasar_a(EstadoOferta.CERRADA)


class ListaEspera:
    """Raíz de agregado: una lista por recurso, parte y franja. Orden de llegada y una oferta vigente a la vez."""

    def __init__(self, id_recurso: str, parte: str, franja: Franja):
        self.id_recurso = id_recurso
        self.parte = parte
        self.franja = franja
        self._fila: list[str] = []
        self._ofertas: list[Oferta] = []

    @staticmethod
    def clave(id_recurso: str, parte: str, franja: Franja) -> str:
        return f"{id_recurso}|{parte}|{franja.inicio.isoformat()}|{franja.duracion_min}"

    def unirse(self, id_solicitante: str) -> int:
        if id_solicitante in self._fila:
            raise ReglaDeNegocioError(f"{id_solicitante} ya está en la lista (posición {self.posicion(id_solicitante)})")
        self._fila.append(id_solicitante)
        return self.posicion(id_solicitante)

    def posicion(self, id_solicitante: str) -> int:
        return self._fila.index(id_solicitante) + 1

    def oferta_vigente(self) -> Oferta | None:
        return next((o for o in self._ofertas if o.estado is EstadoOferta.PENDIENTE), None)

    def ofrecer_siguiente(self, ahora: datetime) -> Oferta | None:
        if self.oferta_vigente() or not self._fila:
            return None
        oferta = Oferta(self._fila.pop(0), ahora)
        self._ofertas.append(oferta)
        return oferta

    def verificar_aceptacion(self, id_solicitante: str, ahora: datetime) -> None:
        oferta = self.oferta_vigente()
        if oferta is None or oferta.id_solicitante != id_solicitante:
            raise OfertaNoVigenteError("No hay una oferta pendiente para este usuario")
        if ahora >= oferta.vence_en:
            raise OfertaNoVigenteError("La oferta ya venció")

    def registrar_ocupacion(self, id_solicitante: str, ahora: datetime) -> tuple[str, Oferta] | None:
        oferta = self.oferta_vigente()
        if oferta is None:
            return None
        if oferta.id_solicitante != id_solicitante:
            oferta.cerrar()
            return "cerrada", oferta
        if ahora < oferta.vence_en:
            oferta.aceptar(ahora)
            return "aceptada", oferta
        oferta.vencer(ahora)
        return "vencida", oferta

    def cerrar_oferta_de(self, id_solicitante: str) -> None:
        oferta = self.oferta_vigente()
        if oferta and oferta.id_solicitante == id_solicitante:
            oferta.cerrar()

    def estado_oferta_de(self, id_solicitante: str) -> EstadoOferta | None:
        ofertas = [o for o in self._ofertas if o.id_solicitante == id_solicitante]
        return ofertas[-1].estado if ofertas else None

    def vencer_oferta(self, ahora: datetime) -> Oferta | None:
        oferta = self.oferta_vigente()
        if oferta is None or ahora < oferta.vence_en:
            return None
        oferta.vencer(ahora)
        return oferta
