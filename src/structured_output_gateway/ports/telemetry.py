"""Telemetry and observability port."""

from abc import ABC, abstractmethod


class TelemetryPort(ABC):
    """Abstract telemetry recording port."""

    @abstractmethod
    def record_request_metric(
        self, schema_name: str, schema_version: str, status: str, latency_ms: float
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def record_provider_call_metric(
        self, provider: str, model: str, outcome: str, latency_ms: float
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def record_validation_failure_metric(
        self, schema_name: str, schema_version: str, layer: str, issue_code: str
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def record_repair_metric(self, schema_name: str, schema_version: str, outcome: str) -> None:
        raise NotImplementedError


class NoOpTelemetry(TelemetryPort):
    """Default no-op telemetry adapter."""

    def record_request_metric(
        self, schema_name: str, schema_version: str, status: str, latency_ms: float
    ) -> None:
        pass

    def record_provider_call_metric(
        self, provider: str, model: str, outcome: str, latency_ms: float
    ) -> None:
        pass

    def record_validation_failure_metric(
        self, schema_name: str, schema_version: str, layer: str, issue_code: str
    ) -> None:
        pass

    def record_repair_metric(self, schema_name: str, schema_version: str, outcome: str) -> None:
        pass
