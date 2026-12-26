"""Typed errors raised by the M4 training engine and worker boundaries."""

from __future__ import annotations


class TrainingEngineError(Exception):
    """A safe, code-bearing training failure. Messages never contain secrets or paths."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class TrainingCancelled(Exception):
    """The job owner requested cancellation and the worker stopped at a safe step."""


class TrainingLeaseLost(Exception):
    """The worker no longer owns the job lease and must not update the job."""
