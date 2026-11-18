class NexusError(Exception):
    code: str = "nexus_error"
    http_status: int = 500

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(NexusError):
    code = "not_found"
    http_status = 404


class ValidationFailed(NexusError):
    code = "validation_failed"
    http_status = 422