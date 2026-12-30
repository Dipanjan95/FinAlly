"""Errors that are reported to the user."""


class ApiError(Exception):
    """A request that can't be done. Routes return it as {detail: message}."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
