"""Errors whose text is safe and useful to show to the person using the app."""


class UserError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", status: int = 400):
        super().__init__(message)
        self.code, self.message, self.hint, self.status = code, message, hint, status

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "hint": self.hint}


class Cancelled(Exception):
    """The person cancelled, so the job stops at the next checkpoint."""
