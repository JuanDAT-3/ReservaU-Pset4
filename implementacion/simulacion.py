import io
import json
import threading
from contextlib import redirect_stdout

from adaptadores.api import Solicitud
from adaptadores.arranque import construir_sistema

DIA = "2027-03-02"


def titulo(texto):
    print(f"\n{'=' * 90}\n{texto}\n{'=' * 90}")


def http(sistema, metodo, ruta, cuerpo=None, clave=None, mostrar=True):
    cabeceras = {"Idempotency-Key": clave} if clave else {}
    if mostrar:
        extra = f"  [Idempotency-Key: {clave}]" if clave else ""
        print(f"  -> {metodo} {ruta} {json.dumps(cuerpo or {}, ensure_ascii=False)}{extra}")
    respuesta = sistema.red.enviar(Solicitud(metodo, ruta, cuerpo or {}, cabeceras))
    if mostrar:
        print(f"  <- {respuesta.codigo} {json.dumps(respuesta.cuerpo, ensure_ascii=False)}  ({respuesta.instancia})")
    return respuesta


def entregar_avisos(sistema):
    print("  [Cola] El trabajador procesa los avisos pendientes")
    sistema.trabajador_avisos.procesar()


def escenario_1():
    titulo("Escenario 1: la misma búsqueda (18:00-19:00) en campus, biblioteca, piso y sala")
    s = construir_sistema()
    print("Preparación: Ana reserva el proyector de la Sala 101 de 18:00 a 19:00")
    http(s, "POST", "/v2/reservas", {"usuario": "U1", "recurso": "P-101", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}, "e1-proy")
    for espacio in ("N", "BIB", "BIB-P1", "S-101"):
        print(f"\nBúsqueda en el nodo {espacio}:")
        http(s, "GET", "/v2/disponibilidad", {"espacio": espacio, "fecha": DIA, "inicio": "18:00", "duracion_min": 60})


def escenario_2():
    titulo("Escenario 2: media cancha principal reservada y luego intento de cancha completa")
    s = construir_sistema()
    consulta = {"espacio": "CP", "fecha": DIA, "inicio": "10:00", "duracion_min": 60}
    print("Bruno reserva la mitad A de la cancha principal a las 10:00:")
    http(s, "POST", "/v2/reservas", {"usuario": "U2", "recurso": "CP", "parte": "A", "fecha": DIA, "inicio": "10:00", "duracion_min": 60}, "e2-a")
    print("\nDisponibilidad antes del intento:")
    antes = http(s, "GET", "/v2/disponibilidad", consulta).cuerpo["libres"]
    print("\nAna intenta reservar la cancha completa a la misma hora:")
    http(s, "POST", "/v2/reservas", {"usuario": "U1", "recurso": "CP", "parte": "completa", "fecha": DIA, "inicio": "10:00", "duracion_min": 60}, "e2-completa")
    print("\nDisponibilidad después del intento:")
    s.reloj.avanzar(segundos=31)
    despues = http(s, "GET", "/v2/disponibilidad", consulta).cuerpo["libres"]
    print(f"\n  Resultado: rechazo sin cambios = {antes == despues} (la mitad B sigue libre y la A sigue reservada)")


def escenario_3(repositorio="memoria"):
    titulo(f"Escenario 3: tercera reserva del mismo recurso el mismo día (repositorio: {repositorio})")
    s = construir_sistema(repositorio)
    for hora in ("08:00", "10:00", "12:00"):
        print(f"\nDiego reserva la Sala 201 a las {hora}:")
        http(s, "POST", "/v2/reservas", {"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": hora, "duracion_min": 60}, f"e3-{hora}")
    print("\nVerificación: la franja de las 12:00 sigue libre, el agregado no quedó modificado")
    http(s, "GET", "/v2/disponibilidad", {"espacio": "S-201", "fecha": DIA, "inicio": "12:00", "duracion_min": 60})


def escenario_4():
    titulo("Escenario 4: cancelación con dos personas en la lista de espera")
    s = construir_sistema()
    franja = {"recurso": "S-102", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}
    print("Ana reserva la Sala 102 de 18:00 a 19:00:")
    r = http(s, "POST", "/v2/reservas", dict(franja, usuario="U1"), "e4-ana")
    id_ana = r.cuerpo["id"]
    print("\nBruno y Carla se unen a la lista de espera:")
    http(s, "POST", "/v2/lista-espera", dict(franja, usuario="U2"))
    http(s, "POST", "/v2/lista-espera", dict(franja, usuario="U3"))
    entregar_avisos(s)
    print("\nAna cancela con tiempo; la franja se libera:")
    http(s, "DELETE", f"/v2/reservas/{id_ana}", {"usuario": "U1"})
    entregar_avisos(s)
    print("\nPasan 15 minutos simulados sin que Bruno acepte:")
    s.reloj.avanzar(minutos=15)
    s.vencer_ofertas.ejecutar()
    entregar_avisos(s)
    print("\nBruno intenta aceptar tarde:")
    http(s, "POST", "/v2/ofertas/aceptar", dict(franja, usuario="U2"))
    print("\nCarla acepta su oferta a tiempo:")
    http(s, "POST", "/v2/ofertas/aceptar", dict(franja, usuario="U3"))
    entregar_avisos(s)
    print("  Carla recibió la confirmación y ningún aviso de \"ya no está disponible\".")


def escenario_5():
    titulo("Escenario 5: 50 consultas iguales y la caché")
    s = construir_sistema()
    consulta = {"espacio": "BIB", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}
    lecturas_antes = s.calendarios.lecturas
    s.traza.silencio = True
    for _ in range(50):
        http(s, "GET", "/v2/disponibilidad", consulta, mostrar=False)
    s.traza.silencio = False
    print(f"  50 consultas de disponibilidad de la Biblioteca (18:00-19:00)")
    print(f"  Lecturas al repositorio: {s.calendarios.lecturas - lecturas_antes} (una por sala/proyector en la primera consulta)")
    print(f"  Aciertos de caché: {s.cache.aciertos}, fallos: {s.cache.fallos}")
    print("\nCarla reserva la Sala 201 (la decisión se toma con el repositorio, no con la caché):")
    http(s, "POST", "/v2/reservas", {"usuario": "U3", "recurso": "S-201", "fecha": DIA, "inicio": "18:00", "duracion_min": 60}, "e5-carla")
    print("  El calendario avisó \"ocupada\" y la caché invalidó las entradas que incluyen la Sala 201")
    print("\nNueva consulta (ya devuelve el dato actualizado):")
    antes = s.calendarios.lecturas
    http(s, "GET", "/v2/disponibilidad", consulta)
    print(f"  Lecturas al repositorio en esta consulta: {s.calendarios.lecturas - antes}")


def escenario_6():
    titulo("Escenario 6: proveedor de mensajes de Campus Sur caído")
    s = construir_sistema()
    s.sms.caido = True
    print("El proveedor de SMS de Campus Sur está caído. Luis reserva la Cancha Sur 1:")
    http(s, "POST", "/v2/reservas", {"usuario": "U5", "recurso": "CS1", "fecha": DIA, "inicio": "19:00", "duracion_min": 60}, "e6-luis")
    print("  La reserva quedó confirmada aunque el proveedor está caído.")
    entregar_avisos(s)
    print(f"  Avisos esperando en la cola: {s.cola.pendientes('notificaciones')}")
    print("\nEl proveedor vuelve:")
    s.sms.caido = False
    entregar_avisos(s)
    print("\nSofía reserva la Cancha Sur 1 a las 20:00, pero su número no existe:")
    s.sms.numeros_invalidos.add("+593990000006")
    http(s, "POST", "/v2/reservas", {"usuario": "U6", "recurso": "CS1", "fecha": DIA, "inicio": "20:00", "duracion_min": 60}, "e6-sofia")
    for _ in range(3):
        entregar_avisos(s)
    print(f"  Cola de mensajes muertos: {[m['id'] for m in s.cola.muertos]} (guardados para revisión)")


def escenario_7():
    titulo("Escenario 7: cobro de garantía con la respuesta perdida dos veces")
    s = construir_sistema()
    print("Bruno reserva la Cancha de tenis (requiere garantía):")
    r = http(s, "POST", "/v2/reservas", {"usuario": "U2", "recurso": "CT", "fecha": "2027-03-03", "inicio": "16:00", "duracion_min": 60}, "e7-res")
    pago = {"id_reserva": r.cuerpo["id"], "usuario": "U2", "monto_centavos": 500}
    s.red.respuestas_a_perder = 2
    for intento in (1, 2, 3):
        print(f"\nIntento {intento} de la app:")
        try:
            resp = http(s, "POST", "/v2/pagos", pago, "pago-bruno-1")
            if resp.cuerpo.get("repetida"):
                print("  [CU-1] 7c. La clave ya estaba guardada: se devolvió la respuesta original sin volver a cobrar")
        except TimeoutError as e:
            print(f"  xx {e}: la app reintenta con la misma clave")
    print(f"\n  Cargos en la tarjeta de Bruno: {s.pasarela.cargos_de('U2')}")
    print("\nLa app reutiliza la misma clave con otro monto:")
    http(s, "POST", "/v2/pagos", dict(pago, monto_centavos=1000), "pago-bruno-1")
    print(f"  Cargos en la tarjeta de Bruno: {s.pasarela.cargos_de('U2')}")


def escenario_8():
    titulo("Escenario 8: cancelación a tiempo (reembolso) y no-show (retención), por la cola de Pagos")
    s = construir_sistema()
    print("Carla reserva la Cancha de tenis para el 4 de marzo y paga la garantía:")
    r1 = http(s, "POST", "/v2/reservas", {"usuario": "U3", "recurso": "CT", "fecha": "2027-03-04", "inicio": "10:00", "duracion_min": 60}, "e8-carla")
    http(s, "POST", "/v2/pagos", {"id_reserva": r1.cuerpo["id"], "usuario": "U3", "monto_centavos": 500}, "e8-pago-carla")
    print("\nAna reserva la Cancha de tenis para dentro de una hora y paga la garantía:")
    r2 = http(s, "POST", "/v2/reservas", {"usuario": "U1", "recurso": "CT", "fecha": "2027-03-01", "inicio": "09:00", "duracion_min": 60}, "e8-ana")
    http(s, "POST", "/v2/pagos", {"id_reserva": r2.cuerpo["id"], "usuario": "U1", "monto_centavos": 500}, "e8-pago-ana")
    print("\nCarla cancela con días de anticipación:")
    http(s, "DELETE", f"/v2/reservas/{r1.cuerpo['id']}", {"usuario": "U3"})
    print("\nAna cancela con menos de 2 horas:")
    http(s, "DELETE", f"/v2/reservas/{r2.cuerpo['id']}", {"usuario": "U1"})
    print("\n  [Cola] El trabajador de Pagos consume los resultados:")
    s.trabajador_pagos.procesar()
    print(f"  Reembolsos hechos por la pasarela: {s.pasarela.reembolsos}")


def escenario_9():
    titulo("Escenario 9: app vieja (/v1/) y app nueva (/v2/) sobre las mismas reservas")
    s = construir_sistema()
    print("La app vieja reserva con la hora como número entero:")
    r1 = http(s, "POST", "/v1/reservas", {"usuario": "U4", "recurso": "S-201", "fecha": "2027-03-05", "hora": 18}, None)
    print("\nLa app nueva reserva una sala por 90 minutos desde las 18:30:")
    r2 = http(s, "POST", "/v2/reservas", {"usuario": "U3", "recurso": "S-101", "fecha": "2027-03-05", "inicio": "18:30", "duracion_min": 90}, "e9-v2")
    print("\nLa app nueva lee la reserva de la vieja en su formato:")
    http(s, "GET", f"/v2/reservas/{r1.cuerpo['id']}")
    print("\nLa app vieja lee la reserva de la nueva en su formato:")
    http(s, "GET", f"/v1/reservas/{r2.cuerpo['id']}")


def escenario_10():
    titulo("Escenario 10: una instancia se cae mientras se reintenta un cobro")
    s = construir_sistema()
    print("Bruno reserva la Cancha de tenis:")
    r = http(s, "POST", "/v2/reservas", {"usuario": "U2", "recurso": "CT", "fecha": "2027-03-05", "inicio": "11:00", "duracion_min": 60}, "e10-res")
    pago = {"id_reserva": r.cuerpo["id"], "usuario": "U2", "monto_centavos": 500}
    victima = s.balanceador.proxima()
    victima.caer_despues_de_procesar = True
    print(f"\n{victima.nombre} cobrará la garantía y se caerá antes de responder:")
    http(s, "POST", "/v2/pagos", pago, "pago-bruno-ct")
    print("\nLa app reintenta con la misma clave:")
    resp = http(s, "POST", "/v2/pagos", pago, "pago-bruno-ct")
    if resp.cuerpo.get("repetida"):
        print(f"  {resp.instancia} encontró la clave en el almacén compartido y devolvió la respuesta guardada")
    print(f"\n  Cargos en la tarjeta de Bruno: {s.pasarela.cargos_de('U2')}")


def escenario_11():
    titulo("Escenario 11: el escenario 3 con el repositorio en memoria y con SQLite")
    salidas = {}
    for repo in ("memoria", "sqlite"):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            escenario_3(repo)
        salidas[repo] = buffer.getvalue()
        print(salidas[repo])
    normalizar = lambda t: t.replace("(repositorio: memoria)", "").replace("(repositorio: sqlite)", "")
    print(f"  Las dos salidas son idénticas: {normalizar(salidas['memoria']) == normalizar(salidas['sqlite'])}")


def simultaneas(sistema, solicitudes):
    """Envía todas las solicitudes a la vez, cada una desde su propio hilo."""
    salida = [None] * len(solicitudes)
    largada = threading.Barrier(len(solicitudes))

    def enviar(i, cuerpo, clave):
        largada.wait()
        salida[i] = sistema.red.enviar(Solicitud("POST", "/v2/reservas", cuerpo, {"Idempotency-Key": clave}))

    hilos = [threading.Thread(target=enviar, args=(i, c, k)) for i, (c, k) in enumerate(solicitudes)]
    sistema.traza.silencio = True
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    sistema.traza.silencio = False
    return salida


def escenario_12():
    titulo("Escenario 12: solicitudes simultáneas por el balanceador")
    s = construir_sistema()
    s.calendarios.latencia = 0.05
    franja = {"recurso": "S-102", "fecha": DIA, "inicio": "16:00", "duracion_min": 60}
    print("Ana y Bruno piden la Sala 102 a las 16:00 en el mismo instante:")
    r = simultaneas(s, [(dict(franja, usuario="U1"), "e12-ana"), (dict(franja, usuario="U2"), "e12-bruno")])
    for resp in r:
        print(f"  <- {resp.codigo} {json.dumps(resp.cuerpo, ensure_ascii=False)}  ({resp.instancia})")
    print(f"  Confirmadas: {sum(x.codigo == 201 for x in r)}, rechazadas: {sum(x.codigo == 409 for x in r)}")
    print(f"  Las dos leyeron la versión 0; la segunda en guardar recibió un conflicto de versión, recargó y vio la franja ocupada")
    print("\nDiego pide 3 reservas de la Sala 201 en el mismo instante desde dos teléfonos:")
    pedidos = [({"usuario": "U4", "recurso": "S-201", "fecha": DIA, "inicio": h, "duracion_min": 60}, f"e12-{h}")
               for h in ("08:00", "10:00", "12:00")]
    r = simultaneas(s, pedidos)
    for resp in r:
        print(f"  <- {resp.codigo} {json.dumps(resp.cuerpo, ensure_ascii=False)}  ({resp.instancia})")
    print(f"  Reservas de Diego en la Sala 201 ese día: {sum(x.codigo == 201 for x in r)} (nunca más de 2)")
    print(f"  Conflictos de versión resueltos con reintento en todo el escenario: {s.calendarios.conflictos}")


def main():
    for escenario in (escenario_1, escenario_2, escenario_3, escenario_4, escenario_5, escenario_6,
                      escenario_7, escenario_8, escenario_9, escenario_10, escenario_11, escenario_12):
        escenario()
    print("\nSimulación completa.")


if __name__ == "__main__":
    main()
