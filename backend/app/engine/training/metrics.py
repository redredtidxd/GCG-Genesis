"""Training metric collection without external dependencies."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass
class MetricRecord:
    kind: str
    step: int
    epoch: int
    loss: float
    learning_rate: float | None = None
    grad_norm: float | None = None
    tokens_processed: int = 0
    tokens_per_second: float | None = None

    def as_dict(self) -> dict:
        return asdict(self)


class MetricsTracker:
    def __init__(self) -> None:
        self.records: list[MetricRecord] = []
        self.latest_train: MetricRecord | None = None
        self.latest_validation: MetricRecord | None = None

    def record_train(
        self,
        *,
        step: int,
        epoch: int,
        loss: float,
        learning_rate: float,
        grad_norm: float | None,
        tokens_processed: int,
        tokens_per_second: float,
    ) -> MetricRecord:
        record = MetricRecord(
            kind="train",
            step=step,
            epoch=epoch,
            loss=loss,
            learning_rate=learning_rate,
            grad_norm=grad_norm,
            tokens_processed=tokens_processed,
            tokens_per_second=tokens_per_second,
        )
        self.records.append(record)
        self.latest_train = record
        return record

    def record_validation(
        self,
        *,
        step: int,
        epoch: int,
        loss: float,
        tokens_processed: int,
    ) -> MetricRecord:
        record = MetricRecord(
            kind="validation",
            step=step,
            epoch=epoch,
            loss=loss,
            tokens_processed=tokens_processed,
        )
        self.records.append(record)
        self.latest_validation = record
        return record

    def as_dicts(self) -> list[dict]:
        return [record.as_dict() for record in self.records]
