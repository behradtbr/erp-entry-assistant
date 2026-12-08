import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=4000)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    form: str | None
    fields: dict[str, str | int | float | None]


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    fields: dict[str, Any]


class Version(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)


def validate_fields(form: dict, fields: dict) -> tuple[dict, dict]:
    """Normalize schema fields. Never silently discard model-supplied unknown fields."""
    clean, errors = {}, {}
    schema = form["fields"]
    for unknown in fields.keys() - schema.keys():
        errors[unknown] = "This field is not allowed."
    for key, spec in schema.items():
        value = fields.get(key)
        if value is None or isinstance(value, str) and not value.strip():
            if spec.get("required"):
                errors[key] = "This field is required."
            continue
        try:
            kind = spec["type"]
            if isinstance(value, bool) or isinstance(value, (dict, list)):
                raise ValueError("Enter a single value.")
            if kind in {"string", "email", "enum", "date"}:
                if not isinstance(value, str):
                    raise ValueError("Enter text.")
                value = value.strip()
                if len(value) > spec.get("max_length", 500):
                    raise ValueError("This value is too long.")
                if any(ord(c) < 32 for c in value):
                    raise ValueError("Control characters are not allowed.")
                if kind == "email":
                    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
                        raise ValueError("Enter a valid email address.")
                    value = value.lower()
                if kind == "enum":
                    value = value.upper()
                    if value not in spec["values"]:
                        raise ValueError("Choose one of: " + ", ".join(spec["values"]))
                if kind == "date":
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                        raise ValueError("Use YYYY-MM-DD.")
                    value = date.fromisoformat(value).isoformat()
            else:
                n = Decimal(str(value))
                if not n.is_finite():
                    raise ValueError("Enter a finite number.")
                if n < Decimal(str(spec.get("minimum", "-1e20"))) or n > Decimal(str(spec.get("maximum", "1e20"))):
                    raise ValueError("This number is outside the allowed range.")
                if kind == "integer":
                    if n != n.to_integral_value():
                        raise ValueError("Enter a whole number.")
                    value = int(n)
                else:
                    if n != n.quantize(Decimal("0.01")):
                        raise ValueError("Use no more than two decimal places.")
                    value = format(n, ".2f")
            clean[key] = value
        except (ValueError, InvalidOperation) as e:
            errors[key] = str(e) if isinstance(e, ValueError) else "Enter a valid number."
    return clean, errors
