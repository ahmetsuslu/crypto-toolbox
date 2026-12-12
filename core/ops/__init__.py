"""Araç modüllerini toplar ve tek bir Registry döndürür."""
from __future__ import annotations

from ..operation import Registry


def build_registry() -> Registry:
    reg = Registry()
    from . import (encoding, textops, transform, classical, bitwise, hashing, modern, analysis,
                   signatures, codepage)

    for mod in (encoding, textops, transform, classical, bitwise, hashing, modern, analysis, signatures,
                codepage):
        reg.register_all(mod.OPERATIONS)
    return reg
