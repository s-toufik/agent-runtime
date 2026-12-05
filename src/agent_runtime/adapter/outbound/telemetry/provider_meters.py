from typing import Any, Never

from opentelemetry import metrics


class ProviderMeters(metrics.MeterProvider):
    def __init__(self, provider: Any) -> None:
        self._provider = provider

    def get_meter(
        self,
        name: str,
        version: str | None = None,
        schema_url: str | None = None,
        attributes: Any = None,
        **_kwargs: Never,
    ) -> metrics.Meter:
        return self._provider.meter(name)


def register_meters(provider: Any) -> None:
    metrics.set_meter_provider(ProviderMeters(provider))
