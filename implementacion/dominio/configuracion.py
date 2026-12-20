from datetime import time, timedelta


class ConfiguracionReglas:
    """Singleton (RNF-04): único lugar donde viven los valores de las reglas."""

    _instancia = None

    def __new__(cls):
        if cls._instancia is None:
            inst = super().__new__(cls)
            inst.hora_limite_prioridad = time(18, 0)
            inst.ventana_cancelacion_estudiante = timedelta(hours=2)
            inst.ventana_cancelacion_capitan = timedelta(hours=24)
            inst.max_no_shows_mes = 3
            inst.dias_suspension = 7
            inst.max_reservas_por_dia = 2
            inst.minutos_oferta = 15
            inst.garantia_centavos = 500
            inst.intentos_notificacion = 3
            inst.ttl_cache_segundos = 30
            cls._instancia = inst
        return cls._instancia
