"""ReservaU en el navegador. La interfaz solo habla con la API /v2/ por HTTP, a través de cliente.py."""

from datetime import date, time, timedelta

import cliente as api
import streamlit as st

# Datos iniciales que carga la API. La web no importa el dominio: solo conoce sus identificadores.
USUARIOS = {
    "U1": "Ana · estudiante", "U2": "Bruno · estudiante", "U3": "Carla · estudiante", "U4": "Diego · estudiante",
    "U5": "Luis · capitán", "U6": "Sofía · capitán", "U7": "Marco · administrador",
}
ESPACIOS = {"N": "Campus Norte", "BIB": "Biblioteca", "BIB-P1": "Biblioteca, piso 1", "BIB-P2": "Biblioteca, piso 2",
            "DEP": "Complejo deportivo", "S": "Campus Sur", "DEP-S": "Complejo deportivo Sur"}
RECURSOS = {"S-101": "Sala 101", "S-102": "Sala 102", "S-201": "Sala 201", "P-101": "Proyector de la Sala 101",
            "CP": "Cancha principal", "CT": "Cancha de tenis", "E-BAL": "Balones", "CS1": "Cancha Sur 1"}
PARTES = {"CP": {"completa": "Cancha completa", "A": "Mitad A", "B": "Mitad B"}}
DURACIONES = [30, 60, 90, 120]
CAMPOS_DE_RESERVA = ("id", "recurso", "parte", "fecha", "inicio", "duracion_min", "estado")
FALLA_AL_ENVIAR = ("No llegó la respuesta de la API, así que no se sabe si {accion}. Vuelve a pulsar «{boton}»: "
                   "se reenvía con la misma Idempotency-Key y no se {efecto} dos veces.")


@st.cache_resource
def obtener_cliente() -> api.ClienteReservaU:
    return api.crear_cliente()


@st.cache_data(ttl=30, show_spinner=False)
def estado_de_la_api(url_base: str) -> dict | None:
    try:
        return obtener_cliente().salud()
    except api.ErrorDeReservaU:
        return None


# --- Estado de la sesión (st.session_state sobrevive a cada ejecución del script) ----------------------------------

def claves() -> api.ClavesIdempotentes:
    return api.ClavesIdempotentes(st.session_state.setdefault("claves", {}))


def mis_reservas(usuario: str) -> dict:
    return st.session_state.setdefault("reservas", {}).setdefault(usuario, {})


def registrar(usuario: str, reserva: dict) -> dict:
    guardada = mis_reservas(usuario).setdefault(reserva["id"], {"garantia": None})
    guardada.update({campo: reserva[campo] for campo in CAMPOS_DE_RESERVA if campo in reserva})
    if reserva.get("garantia") and guardada["garantia"] is None:
        guardada["garantia"] = "pendiente"
    return guardada


def avisar(tipo: str, texto: str) -> None:
    st.session_state.setdefault("avisos", []).append((tipo, texto))


def mostrar_avisos() -> None:
    for tipo, texto in st.session_state.pop("avisos", []):
        getattr(st, tipo)(texto)


def nombre(id_espacio: str) -> str:
    return f"{ESPACIOS.get(id_espacio) or RECURSOS.get(id_espacio, id_espacio)} ({id_espacio})"


def descripcion(reserva: dict) -> str:
    parte = PARTES.get(reserva["recurso"], {}).get(reserva.get("parte"))
    return (f"{nombre(reserva['recurso'])}{f', {parte.lower()}' if parte else ''} · {reserva['fecha']} "
            f"a las {reserva['inicio']} · {reserva['duracion_min']} min")


# --- Pantallas -----------------------------------------------------------------------------------------------------

def barra_lateral(cliente: api.ClienteReservaU) -> str:
    st.sidebar.header("ReservaU")
    usuario = st.sidebar.selectbox("Usuario", list(USUARIOS), format_func=lambda u: f"{u} · {USUARIOS[u]}",
                                   key="usuario")
    st.sidebar.caption("Sin autenticación: cada solicitud se envía a nombre del usuario elegido.")
    salud = estado_de_la_api(cliente.url_base)
    if salud:
        st.sidebar.caption(f"API {salud.get('entorno', '?')} · versión {str(salud.get('commit', '?'))[:7]}")
    else:
        st.sidebar.warning("La API no responde en este momento.")
    return usuario


def campos_de_franja(prefijo: str) -> tuple[str, str, int]:
    columna_fecha, columna_inicio, columna_duracion = st.columns(3)
    fecha = columna_fecha.date_input("Fecha", value=date.today() + timedelta(days=1), key=f"{prefijo}_fecha")
    inicio = columna_inicio.time_input("Inicio", value=time(10, 0), step=timedelta(minutes=30), key=f"{prefijo}_inicio")
    duracion = columna_duracion.selectbox("Duración (min)", DURACIONES, index=1, key=f"{prefijo}_duracion")
    return fecha.isoformat(), inicio.strftime("%H:%M"), duracion


def pantalla_buscar(cliente: api.ClienteReservaU) -> None:
    with st.form("buscar"):
        espacio = st.selectbox("Dónde buscar", list(ESPACIOS | RECURSOS), format_func=nombre, key="buscar_espacio")
        fecha, inicio, duracion = campos_de_franja("buscar")
        enviado = st.form_submit_button("Buscar", key="buscar")
    if not enviado:
        return
    try:
        libres = cliente.buscar(espacio, fecha, inicio, duracion)
    except api.RechazoDeNegocio as e:
        st.warning(f"No se pudo buscar: {e.mensaje}")
        return
    except api.FallaDeComunicacion:
        st.error("No llegó la respuesta de la API. Intenta de nuevo en unos segundos.")
        return
    if libres:
        st.success(f"Libres en {nombre(espacio)} el {fecha} a las {inicio} ({duracion} min):")
        st.markdown("\n".join(f"- {recurso}" for recurso in libres))
    else:
        st.info("No hay recursos libres en esa franja.")


def pantalla_reservar(cliente: api.ClienteReservaU, usuario: str) -> None:
    recurso = st.selectbox("Recurso", list(RECURSOS), format_func=nombre, key="reservar_recurso")
    parte = None
    if recurso in PARTES:
        parte = st.radio("Parte", list(PARTES[recurso]), format_func=PARTES[recurso].get, horizontal=True,
                         key="reservar_parte")
    fecha, inicio, duracion = campos_de_franja("reservar")
    if st.button("Reservar", type="primary", key="reservar"):
        reservar(cliente, usuario, recurso, parte, fecha, inicio, duracion)


def reservar(cliente: api.ClienteReservaU, usuario: str, recurso: str, parte: str | None, fecha: str, inicio: str,
             duracion: int) -> None:
    datos = {"usuario": usuario, "recurso": recurso, "parte": parte, "fecha": fecha, "inicio": inicio,
             "duracion_min": duracion}
    claves_de_sesion = claves()
    clave = claves_de_sesion.para("reservar", datos)
    try:
        respuesta = cliente.reservar(usuario, recurso, fecha, inicio, duracion, clave=clave, parte=parte)
    except api.SolicitudEnProceso:
        st.info("La solicitud anterior todavía se está procesando. Vuelve a pulsar «Reservar» en unos segundos.")
        return
    except api.RechazoDeNegocio as e:
        claves_de_sesion.descartar("reservar")
        st.warning(f"No se pudo reservar: {e.mensaje}")
        return
    except api.FallaDeComunicacion:
        st.error(FALLA_AL_ENVIAR.format(accion="la reserva se creó", boton="Reservar", efecto="reservará"))
        return
    claves_de_sesion.asociar("reservar", respuesta["id"])
    reserva = registrar(usuario, respuesta)
    if respuesta.get("repetida"):
        avisar_reserva_repetida(cliente, usuario, reserva)
    elif reserva["garantia"] == "pendiente":
        st.success(f"Reserva {reserva['id']} creada: {descripcion(reserva)}. Requiere una garantía de $5.00: "
                   "págala en «Mis reservas» para confirmarla.")
    else:
        st.success(f"Reserva {reserva['id']} confirmada: {descripcion(reserva)}.")


def avisar_reserva_repetida(cliente: api.ClienteReservaU, usuario: str, reserva: dict) -> None:
    try:
        reserva = registrar(usuario, cliente.consultar(reserva["id"]))
    except api.ErrorDeReservaU:
        pass
    if reserva["estado"] == "Activa":
        st.info(f"Esta solicitud ya se había enviado: es la misma reserva {reserva['id']}, no se creó otra.")
    else:
        claves().descartar_por_resultado(reserva["id"])
        st.info(f"Esta solicitud ya se había enviado y creó la reserva {reserva['id']}, que ahora está "
                f"{reserva['estado']}. Vuelve a pulsar «Reservar» para pedir una nueva.")


def pantalla_mis_reservas(cliente: api.ClienteReservaU, usuario: str) -> None:
    mostrar_avisos()
    with st.form("consultar"):
        id_reserva = st.text_input("Agregar una reserva por su id", placeholder="R-001", key="consultar_id")
        if st.form_submit_button("Consultar", key="consultar") and id_reserva.strip():
            consultar(cliente, usuario, id_reserva.strip())
    reservas = mis_reservas(usuario)
    if not reservas:
        st.caption("Todavía no hay reservas de este usuario en esta sesión.")
        return
    for id_reserva, reserva in sorted(reservas.items()):
        with st.container(border=True):
            st.markdown(f"**{id_reserva}** · {descripcion(reserva)}")
            garantia = {"pendiente": " · garantía de $5.00 pendiente", "pagada": " · garantía pagada",
                        "rechazada": " · pago de la garantía rechazado"}
            st.caption(f"Estado: {reserva['estado']}{garantia.get(reserva['garantia'], '')}")
            actualizar_col, pagar_col, cancelar_col = st.columns(3)
            actualizar_col.button("Actualizar estado", key=f"actualizar_{id_reserva}", on_click=actualizar,
                                  args=(usuario, id_reserva))
            if reserva["estado"] == "Activa" and reserva["garantia"] == "pendiente":
                pagar_col.button("Pagar garantía ($5.00)", key=f"pagar_{id_reserva}", type="primary", on_click=pagar,
                                 args=(usuario, id_reserva))
            if reserva["estado"] == "Activa":
                cancelar_col.button("Cancelar", key=f"cancelar_{id_reserva}", on_click=cancelar,
                                    args=(usuario, id_reserva))


def consultar(cliente: api.ClienteReservaU, usuario: str, id_reserva: str) -> None:
    try:
        registrar(usuario, cliente.consultar(id_reserva))
    except api.RechazoDeNegocio as e:
        st.warning(f"No se encontró {id_reserva}: {e.mensaje}")
    except api.FallaDeComunicacion:
        st.error("No llegó la respuesta de la API. Intenta de nuevo en unos segundos.")


# --- Acciones de «Mis reservas» (se ejecutan antes de volver a dibujar la página) ----------------------------------

def actualizar(usuario: str, id_reserva: str) -> None:
    try:
        registrar(usuario, obtener_cliente().consultar(id_reserva))
    except api.ErrorDeReservaU as e:
        avisar("warning", f"No se pudo actualizar {id_reserva}: {e.mensaje}")


def pagar(usuario: str, id_reserva: str) -> None:
    operacion = f"pagar:{id_reserva}"
    claves_de_sesion = claves()
    datos = {"usuario": usuario, "id_reserva": id_reserva, "monto_centavos": api.GARANTIA_CENTAVOS}
    clave = claves_de_sesion.para(operacion, datos)
    try:
        resultado = obtener_cliente().pagar(usuario, id_reserva, clave=clave)
    except api.SolicitudEnProceso:
        avisar("info", "El pago anterior todavía se está procesando. Vuelve a pulsar «Pagar» en unos segundos.")
        return
    except api.RechazoDeNegocio as e:
        claves_de_sesion.descartar(operacion)
        if e.codigo == 402:
            mis_reservas(usuario)[id_reserva]["garantia"] = "rechazada"
        avisar("warning", f"Pago rechazado: {e.mensaje}.")
        actualizar(usuario, id_reserva)
        return
    except api.FallaDeComunicacion:
        avisar("error", FALLA_AL_ENVIAR.format(accion="el pago se cobró", boton="Pagar garantía", efecto="cobrará"))
        return
    claves_de_sesion.asociar(operacion, id_reserva)
    mis_reservas(usuario)[id_reserva]["garantia"] = "pagada"
    if resultado.get("repetida"):
        avisar("info", f"El pago de {id_reserva} ya se había hecho: no se cobró de nuevo.")
    else:
        avisar("success", f"Garantía de {id_reserva} pagada ({resultado.get('monto', '$5.00')}): la reserva quedó "
                          "confirmada.")


def cancelar(usuario: str, id_reserva: str) -> None:
    try:
        resultado = obtener_cliente().cancelar(usuario, id_reserva)
    except api.RechazoDeNegocio as e:
        avisar("warning", f"No se pudo cancelar {id_reserva}: {e.mensaje}")
        actualizar(usuario, id_reserva)
        return
    except api.FallaDeComunicacion:
        avisar("error", f"No llegó la respuesta de la API, así que no se sabe si {id_reserva} se canceló. Pulsa "
                        "«Actualizar estado» antes de volver a cancelar.")
        return
    reserva = mis_reservas(usuario)[id_reserva]
    reserva["estado"] = resultado["estado"]
    claves().descartar_por_resultado(id_reserva)
    if resultado["estado"] == "NoShow":
        avisar("warning", f"Cancelaste {id_reserva} con menos anticipación de la permitida: cuenta como No-Show.")
    else:
        avisar("success", f"Reserva {id_reserva} cancelada.")


def main() -> None:
    st.set_page_config(page_title="ReservaU")
    cliente = obtener_cliente()
    usuario = barra_lateral(cliente)
    st.title("ReservaU")
    buscar, reservar_tab, mias = st.tabs(["Buscar", "Reservar", "Mis reservas"])
    with buscar:
        pantalla_buscar(cliente)
    with reservar_tab:
        pantalla_reservar(cliente, usuario)
    with mias:
        pantalla_mis_reservas(cliente, usuario)


main()
