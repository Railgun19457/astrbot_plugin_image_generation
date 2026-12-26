"""Stable access to quota semantics that cannot be converted losslessly."""

from .v1.usage import has_reservation_owner, reservation_exempt, reservation_scopes

__all__ = ["has_reservation_owner", "reservation_exempt", "reservation_scopes"]
