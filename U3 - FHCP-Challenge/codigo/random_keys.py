"""Codificación por claves reales para DE y PSO."""

from collections.abc import Sequence
from math import isfinite


def clip_key(value: float) -> float:
    """Recorta una clave finita al intervalo [0, 1]."""
    if not isfinite(value):
        raise ValueError("Las claves deben ser finitas")
    return min(1.0, max(0.0, value))


def decode_keys(keys: Sequence[float], n: int) -> tuple[int, ...]:
    """Ordena los índices por clave creciente, con desempate por índice."""
    if len(keys) != n:
        raise ValueError("Se requiere una clave por vértice")
    if not all(isfinite(key) for key in keys):
        raise ValueError("Las claves deben ser finitas")
    # La ordenación estable conserva el orden creciente de los índices empatados.
    return tuple(sorted(range(n), key=keys.__getitem__))
