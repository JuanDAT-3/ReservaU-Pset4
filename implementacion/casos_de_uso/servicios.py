from dataclasses import dataclass, field

from dominio.espacios import Espacio
from dominio.eventos import ObservadorCalendario

from casos_de_uso.puertos import (
    CacheDisponibilidad,
    ColaMensajes,
    GeneradorIds,
    Reloj,
    RepositorioCalendarios,
    RepositorioListasEspera,
    RepositorioSolicitantes,
    ServicioPagos,
    Trazador,
)


@dataclass
class Servicios:
    """Lo que necesitan los casos de uso: solo puertos y el árbol de espacios del dominio."""

    sedes: list[Espacio]
    calendarios: RepositorioCalendarios
    listas: RepositorioListasEspera
    solicitantes: RepositorioSolicitantes
    cache: CacheDisponibilidad
    cola: ColaMensajes
    reloj: Reloj
    ids: GeneradorIds
    traza: Trazador
    observadores: list[tuple[str, ObservadorCalendario]] = field(default_factory=list)
    pagos: ServicioPagos = None

    def recurso(self, id_recurso: str):
        for sede in self.sedes:
            encontrado = sede.buscar(id_recurso)
            if encontrado:
                return encontrado
        raise KeyError(f"No existe el espacio {id_recurso}")

    def calendario(self, id_recurso: str):
        cal = self.calendarios.obtener(id_recurso)
        for evento, observador in self.observadores:
            cal.suscribir(evento, observador)
        return cal

    def avisar(self, id_usuario: str, mensaje: str, id_recurso: str) -> None:
        sede = self.recurso(id_recurso).sede
        destinatario = self.solicitantes.obtener(id_usuario)
        self.cola.publicar("notificaciones", {"id": self.ids.siguiente("AV"), "destinatario": destinatario.nombre,
                                              "contacto": destinatario.contacto, "sede": sede.id, "mensaje": mensaje})
