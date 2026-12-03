import pytest

import charter
from charter._errors import ConflictError, InvalidError, NotFoundError


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (charter.CharterError, "failed"),
        (InvalidError, "invalid"),
        (NotFoundError, "not_found"),
        (ConflictError, "conflict"),
    ],
)
def test_every_error_is_a_charter_error_with_its_category_on_the_class(
    error: type[charter.CharterError], category: str
) -> None:
    assert issubclass(error, charter.CharterError)
    assert error.category == category


def test_an_error_carries_a_message_and_an_optional_hint() -> None:
    assert (str(charter.CharterError("a: b")), charter.CharterError("a: b").hint) == ("a: b", None)
    assert charter.CharterError("a: b", hint="uv sync").hint == "uv sync"


def test_the_base_error_is_exported() -> None:
    assert "CharterError" in charter.__all__
