"""Application errors. Each maps to one HTTP status (see ``app.main``)."""


class AppError(Exception):
    status_code = 500

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class InvalidInputError(AppError):
    status_code = 422


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class ConfigurationError(AppError):
    """The wrapper is configured with something Keitaro does not have."""

    status_code = 500


class KeitaroError(AppError):
    """Keitaro is unreachable or answered in a way we cannot act on."""

    status_code = 502


class KeitaroNotFoundError(NotFoundError):
    """Keitaro answered 404 for the requested entity."""


class KeitaroRejectedError(InvalidInputError):
    """Keitaro refused the payload (its validation message is passed through)."""
