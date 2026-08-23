"""Deterministic, research-only quantitative laboratory."""

from atlas_finance.quant.config import QuantConfig, load_quant_config
from atlas_finance.quant.pipeline import QuantRunOutcome, run_quant_baseline

__all__ = ["QuantConfig", "QuantRunOutcome", "load_quant_config", "run_quant_baseline"]
