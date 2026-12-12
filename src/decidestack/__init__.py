"""Zero-dependency decision stack debugger with Pure Safe Rust core."""
from __future__ import annotations

from .engine import (
    audit_decision_bundle,
    read_decision_journal,
    reframe_solomon_distance,
    scan_kahneman_biases,
    unwind_decision_trace,
    verify_license_token,
    verify_popper_falsifiers,
)
from .rust_core import benchmark_backends, using_rust_backend

__version__ = "1.0.2"

__all__ = [
    "__version__",
    "audit_decision_bundle",
    "benchmark_backends",
    "read_decision_journal",
    "reframe_solomon_distance",
    "scan_kahneman_biases",
    "unwind_decision_trace",
    "using_rust_backend",
    "verify_license_token",
    "verify_popper_falsifiers",
]
