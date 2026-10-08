"""Curve shock scenarios on the 1y/5y/10y zero nodes (decimal rates, shocks in bp)."""

from __future__ import annotations

NODE_TENORS = (1.0, 5.0, 10.0)


def apply_shock(nodes: dict[float, float], shock_bp: dict[float, float]) -> dict[float, float]:
    """Return ``nodes`` shifted by ``shock_bp`` (basis points); unshocked nodes are unchanged."""
    unknown = set(shock_bp) - set(nodes)
    if unknown:
        raise ValueError(f"nodos sin tasa base: {sorted(unknown)}")
    return {tenor: rate + shock_bp.get(tenor, 0.0) / 10000.0 for tenor, rate in nodes.items()}


def scenario_definitions() -> list[dict]:
    """Standard scenario set. Twists rotate around 5y with +/-50 bp at the wings."""
    out = []
    for size in (25, 50, 100):
        for sign, tag, word in ((1, "up", "+"), (-1, "down", "-")):
            out.append(
                {
                    "id": f"parallel_{tag}_{size}",
                    "label": f"Paralelo {word}{size} pb",
                    "shocks_bp": {"1": sign * size, "5": sign * size, "10": sign * size},
                }
            )
    out.append(
        {
            "id": "steepener_pivot_5y",
            "label": "Empinamiento con pivote en 5a (1a -50, 10a +50 pb)",
            "shocks_bp": {"1": -50, "5": 0, "10": 50},
        }
    )
    out.append(
        {
            "id": "flattener_pivot_5y",
            "label": "Aplanamiento con pivote en 5a (1a +50, 10a -50 pb)",
            "shocks_bp": {"1": 50, "5": 0, "10": -50},
        }
    )
    for node in (1, 5, 10):
        shocks = {"1": 0, "5": 0, "10": 0}
        shocks[str(node)] = 100
        out.append(
            {
                "id": f"node_{node}_up_100",
                "label": f"Solo nodo {node}a +100 pb",
                "shocks_bp": shocks,
            }
        )
    return out
