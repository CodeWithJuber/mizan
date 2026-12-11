"""Typed errors of the device routes: a stable code, an HTTP status and a sentence that
says what to do next. Never a code, a credential or a device's own words."""

from __future__ import annotations

# One row per code (code, status, sentence), so a code never has a status without its
# sentence or the other way round.
_ERRORS: tuple[tuple[str, int, str], ...] = (
    ("code_invalid", 400, "That code is not valid, was used already or is more than 10 "
     "minutes old: make a new one in Settings → Devices"),
    ("code_kind", 400, "That code is for another kind of device: make a code for this one "
     "in Settings → Devices"),
    ("too_many_devices", 409, "At most 20 devices: remove one in Settings → Devices first"),
    ("unauthorized", 401, "This device is not paired, or was removed: pair it again with a "
     "new code from Settings → Devices"),
    ("not_found", 404, "No such device of yours"),
    ("invalid_request", 422, "The request is not valid"),
    ("rate_limited", 429, "Too many tries; wait a minute and try again"),
    ("store_unavailable", 503, "The device store could not be opened; nothing was changed. "
     "Try again once MIZAN's data directory is writable"),
)  # fmt: skip

STATUS = {code: status for code, status, _sentence in _ERRORS}
MESSAGES = {code: sentence for code, _status, sentence in _ERRORS}


class DeviceError(Exception):
    def __init__(self, code: str, message: str = "", *, headers: dict[str, str] | None = None):
        self.code = code if code in STATUS else "invalid_request"
        self.message = message or MESSAGES[self.code]
        self.headers = headers
        super().__init__(self.code)

    @property
    def status(self) -> int:
        return STATUS[self.code]

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message}

    def body(self) -> dict:
        """The API's one error envelope (``error_body``), with this error's own sentence."""
        return {
            "detail": self.detail(),
            "error": {"code": self.code, "status": self.status, "message": self.message},
        }
