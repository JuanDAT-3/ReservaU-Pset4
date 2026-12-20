"""Doble de prueba de la API /v2 para probar app.py: reservas, cobros y claves de idempotencia en memoria."""

import json

import httpx

LIBRES = {"S-101": "Sala 101", "S-102": "Sala 102", "CT": "Cancha de tenis"}
CON_GARANTIA = {"CP", "CT", "CS1"}


class ApiEnMemoria:
    def __init__(self):
        self.reservas: dict[str, dict] = {}
        self.cobros: list[str] = []
        self.solicitudes: list[httpx.Request] = []
        self.perder_respuestas = 0
        self.rechazar_tarjeta = False
        self._claves: dict[str, tuple] = {}

    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)

    def __call__(self, solicitud: httpx.Request) -> httpx.Response:
        self.solicitudes.append(solicitud)
        cuerpo = json.loads(solicitud.content) if solicitud.content else {}
        clave = solicitud.headers.get("Idempotency-Key")
        if solicitud.method == "POST" and clave:
            codigo, datos = self._idempotente(solicitud, cuerpo, clave)
        else:
            codigo, datos = self._atender(solicitud, cuerpo)
        if self.perder_respuestas:
            self.perder_respuestas -= 1
            raise httpx.ReadTimeout("la respuesta se perdió en la red", request=solicitud)
        return httpx.Response(codigo, json=datos)

    def claves_recibidas(self, ruta: str) -> list[str]:
        return [s.headers.get("Idempotency-Key") for s in self.solicitudes if s.url.path == ruta]

    def _idempotente(self, solicitud, cuerpo, clave):
        huella = (solicitud.url.path, json.dumps(cuerpo, sort_keys=True))
        if clave in self._claves:
            guardada, codigo, datos = self._claves[clave]
            if guardada != huella:
                return 422, {"error": "La misma Idempotency-Key llegó con otro cuerpo"}
            return codigo, dict(datos, repetida=True)
        codigo, datos = self._atender(solicitud, cuerpo)
        self._claves[clave] = (huella, codigo, datos)
        return codigo, datos

    def _atender(self, solicitud, c):
        ruta, metodo = solicitud.url.path, solicitud.method
        if ruta == "/health":
            return 200, {"estado": "ok", "entorno": "pruebas", "commit": "0123456789abcdef"}
        if ruta == "/v2/disponibilidad":
            p = solicitud.url.params
            ocupados = {r["recurso"] for r in self._activas() if (r["fecha"], r["inicio"]) == (p["fecha"], p["inicio"])}
            return 200, {"libres": [n for i, n in LIBRES.items() if i not in ocupados]}
        if ruta == "/v2/reservas" and metodo == "POST":
            return self._reservar(c)
        if ruta.startswith("/v2/reservas/"):
            reserva = self.reservas.get(ruta.rsplit("/", 1)[1])
            if reserva is None:
                return 404, {"error": "No existe la reserva"}
            if metodo == "GET":
                return 200, self._vista(reserva)
            if reserva["estado"] != "Activa":
                return 409, {"error": f"{reserva['id']} está {reserva['estado']}"}
            reserva["estado"] = "Cancelada"
            return 200, {"id": reserva["id"], "estado": "Cancelada"}
        if ruta == "/v2/pagos":
            if self.rechazar_tarjeta:
                self.reservas[c["id_reserva"]]["estado"] = "AnuladaPorAdmin"
                return 402, {"aprobado": False, "motivo": "tarjeta rechazada"}
            self.cobros.append(c["id_reserva"])
            return 201, {"aprobado": True, "id_garantia": f"G-{len(self.cobros):03d}", "monto": "$5.00"}
        return 404, {"error": f"Ruta desconocida {metodo} {ruta}"}

    def _activas(self):
        return [r for r in self.reservas.values() if r["estado"] == "Activa"]

    def _reservar(self, c):
        pedida = (c["recurso"], c["fecha"], c["inicio"])
        if any((r["recurso"], r["fecha"], r["inicio"]) == pedida for r in self._activas()):
            return 409, {"error": f"{c['recurso']} no está disponible en {c['fecha']} {c['inicio']}"}
        reserva = {"id": f"R-{len(self.reservas) + 1:03d}", "usuario": c["usuario"], "recurso": c["recurso"],
                   "parte": c.get("parte") or "unica", "fecha": c["fecha"], "inicio": c["inicio"],
                   "duracion_min": c["duracion_min"], "estado": "Activa"}
        self.reservas[reserva["id"]] = reserva
        respuesta = self._vista(reserva)
        if reserva["recurso"] in CON_GARANTIA:
            respuesta["garantia"] = "pendiente: POST /v2/pagos"
        return 201, respuesta

    @staticmethod
    def _vista(reserva):
        return {k: v for k, v in reserva.items() if k != "usuario"}
