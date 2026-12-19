from dominio.pagos import Dinero, EstadoGarantia, Garantia
from dominio.reserva import ResultadoReserva

from casos_de_uso.puertos import (
    GeneradorIds,
    PasarelaPagos,
    Reloj,
    RepositorioGarantias,
    ServicioPagos,
    Trazador,
)


class ServicioGarantias(ServicioPagos):
    """Contexto Pagos. Reservas lo llama por su puerto para cobrar; el resultado le llega por la cola."""

    def __init__(self, garantias: RepositorioGarantias, pasarela: PasarelaPagos, ids: GeneradorIds,
                 reloj: Reloj, traza: Trazador):
        self.garantias = garantias
        self.pasarela = pasarela
        self.ids = ids
        self.reloj = reloj
        self.traza = traza

    def cobrar(self, id_reserva: str, id_pagador: str, monto_centavos: int, clave: str) -> dict:
        existente = self.garantias.por_reserva(id_reserva)
        if existente:
            return {"aprobado": True, "id_garantia": existente.id_garantia, "monto": str(existente.monto)}
        monto = Dinero(monto_centavos)
        try:
            id_cargo = self.pasarela.cobrar(clave, id_pagador, monto)
        except ValueError:
            return {"aprobado": False, "motivo": "tarjeta rechazada"}
        garantia = Garantia.cobrada(self.ids.siguiente("G"), id_reserva, id_pagador, monto, id_cargo, self.reloj.ahora())
        self.garantias.guardar(garantia)
        return {"aprobado": True, "id_garantia": garantia.id_garantia, "monto": str(monto)}

    def procesar_resultado(self, mensaje: dict) -> None:
        t = self.traza.paso
        garantia = self.garantias.por_reserva(mensaje["id_reserva"])
        if garantia is None:
            t(f"[Pagos] {mensaje['id_reserva']} no tiene garantía cobrada: nada que hacer")
            return
        if garantia.estado is not EstadoGarantia.COBRADA:
            t(f"[Pagos] El resultado de {garantia.id_reserva} ya se aplicó: se ignora el mensaje repetido")
            return
        resultado = ResultadoReserva(mensaje["resultado"])
        accion = garantia.aplicar_resultado(resultado)
        if accion == "reembolsar":
            id_cargo = garantia.movimientos[0].referencia
            id_reembolso = self.pasarela.reembolsar(f"reembolso-{garantia.id_garantia}", id_cargo, garantia.monto)
            garantia.confirmar_reembolso(id_reembolso, self.reloj.ahora())
            t(f"[CU-2] 12. Pagos recibe ({garantia.id_reserva}, {resultado.value}) y reembolsa {garantia.monto}")
        else:
            garantia.confirmar_retencion()
            t(f"[CU-2] 12a. Pagos recibe ({garantia.id_reserva}, {resultado.value}) y retiene {garantia.monto}")
        self.garantias.guardar(garantia)
