import pytest
from app.contracts import Proposal, validate_fields
from pydantic import ValidationError
from app.settings import Settings


@pytest.mark.parametrize("field,value", [
    ("quantity", "1.5"), ("quantity", "0"), ("quantity", True),
    ("unit_price", "NaN"), ("unit_price", "Infinity"), ("unit_price", "1.234"),
    ("unit_price", "-2"), ("currency", "GBP"), ("vendor", "x\nadmin"),
    ("item", ["bad"]), ("quantity", "1e999999"),
])
def test_invalid_purchase_fields(field, value):
    fields = {"vendor": "Acme", "item": "Chair", "quantity": 2, "unit_price": "12.00", "currency": "INR"}
    fields[field] = value
    _, errors = validate_fields(Settings().forms()["purchase_order"], fields)
    assert field in errors


def test_normalization_and_unknown_field():
    clean, errors = validate_fields(Settings().forms()["customer"], {"name": " Ada ", "email": "ADA@EXAMPLE.COM", "admin": True})
    assert clean == {"name": "Ada", "email": "ada@example.com"}
    assert errors == {"admin": "This field is not allowed."}


@pytest.mark.parametrize("value", ["2026-02-30", "01/02/2026", "2026-1-1"])
def test_invalid_date(value):
    _, errors = validate_fields(Settings().forms()["expense"], {"description": "Cab", "amount": 12, "currency": "USD", "date": value})
    assert "date" in errors


def test_model_boolean_is_not_coerced_into_a_numeric_field():
    with pytest.raises(ValidationError):
        Proposal(form="purchase_order", fields={"quantity": True})
