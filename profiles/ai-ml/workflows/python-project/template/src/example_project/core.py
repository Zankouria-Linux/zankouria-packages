"""Funciones puras de ejemplo, comprobables sin dependencias externas."""


def normalize_scores(values: list[float]) -> list[float]:
    """Devuelve valores en [0, 1] o lanza ValueError si la lista esta vacia."""
    if not values:
        raise ValueError("values no puede estar vacio")
    low, high = min(values), max(values)
    if high == low:
        return [0.0 for _ in values]
    return [(value - low) / (high - low) for value in values]
