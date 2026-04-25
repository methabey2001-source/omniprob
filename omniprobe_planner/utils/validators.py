"""Helper functions for input validation."""
from decimal import Decimal, InvalidOperation

def parse_decimal(s: str) -> Decimal:
    try:
        return Decimal(s.replace(',', '.'))
    except InvalidOperation:
        raise ValueError(f"Invalid number: {s}")