"""Reusable DRF field types shared across apps.

This package deliberately holds no models -- it is a plain Python package
imported as ``apps.core`` (it is not listed in ``INSTALLED_APPS``).
"""
from __future__ import annotations

import decimal

from rest_framework import serializers
from rest_framework.fields import smart_str

__all__ = ["RoundedDecimalField"]


class RoundedDecimalField(serializers.DecimalField):
    """A ``DecimalField`` that ROUNDS input to its declared precision
    instead of rejecting it for being "too precise".

    Real device GPS fixes routinely carry far more precision than the
    database columns store (e.g. ``17.441067481999999`` for a 6-dp
    latitude). A plain DRF ``DecimalField`` fails such input with
    "Ensure that there are no more than 6 decimal places.", which broke
    citizen uploads even though the value itself was perfectly valid.

    Behaviour:

    * input is quantized (half-up, or the field's own ``rounding``) to
      ``decimal_places`` BEFORE precision validation, so valid data is
      stored rounded rather than rejected;
    * range checks (``min_value``/``max_value``), ``max_digits`` and type
      checks are untouched -- out-of-range or malformed input still fails
      with a 400 (rounding can never mask an invalid value);
    * anything unparseable falls through to the base-class error path so
      the error message/code stays the standard ``invalid``.
    """

    def to_internal_value(self, data):
        if self.decimal_places is None:  # pragma: no cover - defensive
            return super().to_internal_value(data)
        try:
            value = decimal.Decimal(smart_str(data).strip())
        except (decimal.DecimalException, ValueError, TypeError, AttributeError):
            return super().to_internal_value(data)  # standard "invalid"
        if not value.is_finite():
            return super().to_internal_value(data)  # NaN/Inf -> "invalid"
        quantum = decimal.Decimal(1).scaleb(-int(self.decimal_places))
        try:
            value = value.quantize(
                quantum, rounding=self.rounding or decimal.ROUND_HALF_UP
            )
        except decimal.InvalidOperation:
            # Absurd magnitude (context precision exceeded): let the base
            # class fail honestly on max_digits/max_whole_digits.
            return super().to_internal_value(data)
        return super().to_internal_value(str(value))
