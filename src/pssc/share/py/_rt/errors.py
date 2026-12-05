"""PSS run-time errors (LRM 21.3)."""

__all__ = ["PssError", "PssFatal", "pss_error", "pss_fatal"]


class PssError(Exception):
    """The model reported an error: `error()`, or a `match` nothing
    matched."""


class PssFatal(PssError):
    """`fatal()`: the run stops, with the model's `status`."""

    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def pss_error(text):
    raise PssError(text)


def pss_fatal(status, text):
    raise PssFatal(status, text)
