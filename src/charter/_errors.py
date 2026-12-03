"""The kit's errors: one exported base, and a category on each class (clause 6)."""

from typing import ClassVar, Literal

Category = Literal["invalid", "not_found", "conflict", "unavailable", "failed"]


class CharterError(Exception):
    """Why the kit could not give a verdict. The message is `<what failed>: <why>`."""

    category: ClassVar[Category] = "failed"

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


class InvalidError(CharterError):
    """The claimant, or a suite's entry point, says something that cannot be accepted."""

    category: ClassVar[Category] = "invalid"


class NotFoundError(CharterError):
    """Something the claimant needs is not there."""

    category: ClassVar[Category] = "not_found"


class ConflictError(CharterError):
    """Two things answer to one name."""

    category: ClassVar[Category] = "conflict"
