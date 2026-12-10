"""Read-only institutional VeR cutoffs audit for AIP-V451-PREVIEW.

Run only inside the institutional Windows environment with the existing
CONFIGURED runtime already loaded. Never writes source data or credentials.
The console report contains date/status/counts and exception class only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from aip.product.configured.adapters.configured_portfolio_provider import (
    ConfiguredPortfolioProvider,
)
from aip.product.configured.services.configured_portfolio_var_service import (
    ConfiguredPortfolioVaRService,
)
from aip.product.demo.bootstrap.application_factory import DemoApplicationFactory
from aip.product.demo.configuration.environment_loader import EnvironmentLoader

CUTOFFS = (date(2026, 10, 31), date(2026, 11, 30))


@dataclass(frozen=True)
class CutoffAudit:
    cutoff: date
    status: str
    master_cutoff: date | None = None
    positions: int = 0
    available_vector_dates: int = 0
    calculated_titles: int = 0
    scenarios: int = 0
    observation_count_valid: bool = False
    error_type: str | None = None


def _date_or_none(value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def audit_cutoff(factory: Any, cutoff: date) -> CutoffAudit:
    """Run actual configured provider and VaR service at an explicit cutoff."""
    try:
        factory.set_data_cutoff_date(cutoff)
        provider = factory.container.resolve(ConfiguredPortfolioProvider)
        portfolio = provider.get_portfolio()
    except Exception as exc:
        # Exception messages may contain restricted filenames: do not emit them.
        return CutoffAudit(cutoff, "MASTER_ERROR", error_type=type(exc).__name__)

    master = portfolio.get("portfolio_master") or {}
    master_cutoff = _date_or_none(master.get("valuation_date"))
    positions = portfolio.get("positions") or []
    count = len(positions)

    if master_cutoff != cutoff:
        # A prior-month fallback must never be labeled November-certified.
        return CutoffAudit(cutoff, "MASTER_CUTOFF_MISMATCH", master_cutoff, count)
    if not positions:
        return CutoffAudit(cutoff, "NO_MASTER_POSITIONS", master_cutoff)

    try:
        var_service = factory.container.resolve(ConfiguredPortfolioVaRService)
        result = var_service.calculate(portfolio=portfolio, force_refresh=True)
    except Exception as exc:
        return CutoffAudit(
            cutoff,
            "VAR_ERROR",
            master_cutoff,
            count,
            error_type=type(exc).__name__,
        )

    portfolio_var = result.portfolio_var
    if portfolio_var is None:
        return CutoffAudit(
            cutoff,
            "VAR_NOT_CALCULATED",
            master_cutoff,
            count,
            result.vector_dates_available,
            result.calculated_title_count,
            result.scenario_count,
        )

    real_and_synthetic = all(
        item.real_price_observations + item.synthetic_price_observations == 521
        for item in portfolio_var.positions
    )
    geometry_ok = (
        result.required_prices == 521
        and result.horizon_observations == 21
        and result.scenario_count == 500
        and portfolio_var.scenario_count == 500
        and real_and_synthetic
        and bool(portfolio_var.positions)
    )
    return CutoffAudit(
        cutoff,
        "CALCULATED" if geometry_ok else "VAR_GEOMETRY_MISMATCH",
        master_cutoff,
        count,
        result.vector_dates_available,
        result.calculated_title_count,
        result.scenario_count,
        real_and_synthetic,
    )


def summarize(report: CutoffAudit) -> str:
    """No market values, series, client data, private paths, or tracebacks."""
    selected = report.master_cutoff.isoformat() if report.master_cutoff else "N/D"
    exception = report.error_type or "N/D"
    return (
        f"corte={report.cutoff.isoformat()} "
        f"estado={report.status} "
        f"maestro_corte={selected} "
        f"posiciones={report.positions} "
        f"vectores_fechas={report.available_vector_dates} "
        f"titulos_calculados={report.calculated_titles} "
        f"escenarios={report.scenarios} "
        f"historia_521={'OK' if report.observation_count_valid else 'NO_VERIFICADA'} "
        f"tipo_error={exception}"
    )


def main() -> int:
    try:
        loader = EnvironmentLoader()
        config = loader.load()
    except Exception as exc:
        # Never expose private source paths from configuration exceptions.
        print(f"ERROR: configuracion local: {type(exc).__name__}")
        return 2
    if config.execution_mode != "CONFIGURED" or config.demo_mode_enabled:
        print("ERROR: solo se permite la modalidad CONFIGURED, sin DEMO.")
        return 2
    try:
        factory = DemoApplicationFactory(
            config=config, source_config=loader.load_source_config()
        )
    except Exception as exc:
        print(f"ERROR: inicializacion CONFIGURED: {type(exc).__name__}")
        return 2

    print("AIP | DIAGNOSTICO LOCAL VE-R | solo lectura | sin datos individuales")
    checks = tuple(audit_cutoff(factory, cutoff) for cutoff in CUTOFFS)
    for check in checks:
        print(summarize(check))
    return 0 if all(check.status == "CALCULATED" for check in checks) else 2


if __name__ == "__main__":
    raise SystemExit(main())
