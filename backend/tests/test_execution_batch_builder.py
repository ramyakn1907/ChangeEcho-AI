"""Unit tests for deterministic execution batch construction."""

from __future__ import annotations

from app.schemas.execution_orchestration import ExecutionConcurrencyConfig, ExecutionMode
from app.services.execution_orchestration_service import build_execution_batches


def test_sequential_parallel_and_batched_construction() -> None:
    ids = [10, 20, 30, 40, 50]

    seq = build_execution_batches(
        ids,
        execution_mode=ExecutionMode.SEQUENTIAL,
        concurrency=ExecutionConcurrencyConfig(max_concurrency=4, batch_size=3),
    )
    assert seq == [[10], [20], [30], [40], [50]]

    par = build_execution_batches(
        ids,
        execution_mode=ExecutionMode.PARALLEL,
        concurrency=ExecutionConcurrencyConfig(max_concurrency=2, batch_size=3),
    )
    assert par == [[10, 20], [30, 40], [50]]

    batched = build_execution_batches(
        ids,
        execution_mode=ExecutionMode.BATCHED,
        concurrency=ExecutionConcurrencyConfig(max_concurrency=2, batch_size=3),
    )
    assert batched == [[10, 20, 30], [40, 50]]
