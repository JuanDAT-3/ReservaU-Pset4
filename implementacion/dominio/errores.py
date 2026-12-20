class ReglaDeNegocioError(Exception):
    pass


class ValorInvalidoError(ReglaDeNegocioError):
    pass


class HorarioNoPermitidoError(ReglaDeNegocioError):
    pass


class RecursoNoDisponibleError(ReglaDeNegocioError):
    pass


class RecursoBloqueadoError(RecursoNoDisponibleError):
    pass


class LimiteDiarioError(ReglaDeNegocioError):
    pass


class SolicitanteSuspendidoError(ReglaDeNegocioError):
    pass


class OperacionNoAutorizadaError(ReglaDeNegocioError):
    pass


class ReservaNoActivaError(ReglaDeNegocioError):
    pass


class OfertaNoVigenteError(ReglaDeNegocioError):
    pass


class GarantiaError(ReglaDeNegocioError):
    pass


class ConflictoDeVersionError(Exception):
    pass
