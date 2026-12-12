from abc import ABC, abstractmethod
from datetime import datetime

from dominio.calendario import CalendarioRecurso
from dominio.franja import Franja
from dominio.lista_espera import ListaEspera
from dominio.pagos import Dinero, Garantia
from dominio.solicitante import Solicitante


class RepositorioCalendarios(ABC):
    """Puerto de salida: repositorio de reservas (un calendario por recurso)."""

    @abstractmethod
    def obtener(self, id_recurso: str) -> CalendarioRecurso:
        raise NotImplementedError

    @abstractmethod
    def guardar(self, calendario: CalendarioRecurso) -> None:
        """Control de versión optimista: si otro guardó antes, lanza ConflictoDeVersionError."""
        raise NotImplementedError

    @abstractmethod
    def recurso_de(self, id_reserva: str) -> str:
        raise NotImplementedError


class RepositorioListasEspera(ABC):
    @abstractmethod
    def obtener(self, id_recurso: str, parte: str, franja: Franja) -> ListaEspera:
        raise NotImplementedError

    @abstractmethod
    def guardar(self, lista: ListaEspera) -> None:
        raise NotImplementedError

    @abstractmethod
    def con_oferta_pendiente(self) -> list[ListaEspera]:
        raise NotImplementedError


class RepositorioSolicitantes(ABC):
    @abstractmethod
    def obtener(self, id_usuario: str) -> Solicitante:
        raise NotImplementedError

    @abstractmethod
    def guardar(self, solicitante: Solicitante) -> None:
        raise NotImplementedError


class RepositorioGarantias(ABC):
    @abstractmethod
    def por_reserva(self, id_reserva: str) -> Garantia | None:
        raise NotImplementedError

    @abstractmethod
    def guardar(self, garantia: Garantia) -> None:
        raise NotImplementedError


class Reloj(ABC):
    @abstractmethod
    def ahora(self) -> datetime:
        raise NotImplementedError


class Notificador(ABC):
    """Puerto de salida: proveedor de correo o de mensajes de texto."""

    @abstractmethod
    def enviar(self, destinatario: str, mensaje: str) -> None:
        raise NotImplementedError


class PasarelaPagos(ABC):
    @abstractmethod
    def cobrar(self, clave_idempotencia: str, pagador: str, monto: Dinero) -> str:
        raise NotImplementedError

    @abstractmethod
    def reembolsar(self, clave_idempotencia: str, id_cargo: str, monto: Dinero) -> str:
        raise NotImplementedError


class ColaMensajes(ABC):
    @abstractmethod
    def publicar(self, tema: str, mensaje: dict) -> None:
        raise NotImplementedError


class CacheDisponibilidad(ABC):
    @abstractmethod
    def obtener(self, clave: str) -> list[str] | None:
        raise NotImplementedError

    @abstractmethod
    def guardar(self, clave: str, valor: list[str], ids_recursos: set[str]) -> None:
        raise NotImplementedError


class GeneradorIds(ABC):
    @abstractmethod
    def siguiente(self, prefijo: str) -> str:
        raise NotImplementedError


class Trazador(ABC):
    """Puerto de salida para mostrar cada paso del flujo (el dominio y los casos de uso no imprimen)."""

    @abstractmethod
    def paso(self, texto: str) -> None:
        raise NotImplementedError


class ServicioPagos(ABC):
    """Puerto hacia el contexto Pagos: Reservas pide cobrar la garantía y nunca toca la garantía directamente."""

    @abstractmethod
    def cobrar(self, id_reserva: str, id_pagador: str, monto_centavos: int, clave: str) -> dict:
        raise NotImplementedError
