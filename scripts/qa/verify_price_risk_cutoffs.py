"""Read-only institutional VeR cutoffs audit for AIP-V451-PREVIEW.

Run only inside the institutional Windows environment with the existing
CONFIGURED runtime already loaded. Never writes source data or credentials.
The console report contains date/status/counts and exception class only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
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
    finance_issues: tuple[str, ...] = ()
    var_mm: Decimal | None = None
    exposure_mm: Decimal | None = None
    var_percent: Decimal | None = None


def _close(a: Decimal, b: Decimal) -> bool:
    """Reconcile aggregations within one CRC or one-billionth of exposure."""
    return abs(a - b) <= max(
        Decimal("0.01"), max(abs(a), abs(b)) * Decimal("0.000000000001")
    )


def financial_reconciliation_issues(result: Any) -> tuple[str, ...]:
    """Independent, read-only controls on the completed institutional VeR.

    This checks sums, selected scenario and percentage invariants. It does
    not recalculate prices, overwrite history or change the VeR methodology.
    Codes contain no titles, private paths, amounts or customer information.
    """
    p = result.portfolio_var
    if p is None:
        return ("NO_VAR_RESULT",)

    issues: list[str] = []

    def check(condition: bool, code: str) -> None:
        if not condition:
            issues.append(code)

    n = len(p.positions)
    check(result.status == "CALCULATED", "CALCULATION_NOT_FULLY_COVERED")
    check(result.valuation_date is not None, "VALUATION_DATE_MISSING")
    check(
        result.source_position_count
        == result.eligible_position_count + result.policy_excluded_position_count,
        "SOURCE_POSITION_COUNTS",
    )
    check(
        result.grouped_title_count
        == result.calculated_title_count + result.excluded_title_count,
        "ELIGIBLE_TITLE_COUNTS",
    )
    check(n == result.calculated_title_count, "CALCULATED_TITLE_COUNT")
    check(
        _close(
            result.source_market_value_crc,
            result.eligible_market_value_crc + result.policy_excluded_market_value_crc,
        ),
        "SOURCE_MARKET_VALUE",
    )
    check(
        _close(result.calculated_market_value_crc, p.portfolio_market_value_crc),
        "VAR_EXPOSURE",
    )
    check(
        _close(
            sum((item.market_value_crc for item in p.positions), Decimal("0")),
            p.portfolio_market_value_crc,
        ),
        "TITLE_MARKET_VALUES",
    )

    eligible = result.eligible_market_value_crc
    excluded = result.excluded_market_value_crc
    expected_coverage = (
        min(
            Decimal("100"),
            max(
                Decimal("0"),
                (eligible - excluded) / eligible * Decimal("100"),
            ),
        )
        if eligible > 0
        else Decimal("0")
    )
    check(
        abs(result.coverage_percent - expected_coverage) <= Decimal("0.0001"),
        "HISTORICAL_COVERAGE",
    )
    check(
        result.coverage_percent == Decimal("100") and result.excluded_title_count == 0,
        "FULL_HISTORY_NOT_CONFIRMED",
    )

    scenarios = p.scenario_pnl_crc
    check(len(scenarios) == 500 and p.scenario_count == 500, "SCENARIO_COUNT")
    check(p.var_rank == 25, "VAR_RANK")
    check(p.confidence_level == Decimal("0.95"), "CONFIDENCE_LEVEL")
    check(p.percentile == Decimal("0.05"), "TAIL_PERCENTILE")
    check(
        1 <= p.var_scenario_number <= len(scenarios),
        "SELECTED_SCENARIO_NUMBER",
    )
    if len(scenarios) == 500:
        expected_selected = sorted(scenarios)[24]
        check(
            _close(expected_selected, p.selected_scenario_pnl_crc),
            "SELECTED_SCENARIO_RANK",
        )
        if 1 <= p.var_scenario_number <= 500:
            check(
                _close(
                    scenarios[p.var_scenario_number - 1],
                    p.selected_scenario_pnl_crc,
                ),
                "SELECTED_SCENARIO_INDEX",
            )

    selected = p.selected_scenario_pnl_crc
    check(
        _close(p.portfolio_var_crc, max(Decimal("0"), -selected)),
        "PORTFOLIO_VAR_AMOUNT",
    )
    check(
        _close(
            sum(
                (item.pnl_at_portfolio_var_scenario_crc for item in p.positions),
                Decimal("0"),
            ),
            selected,
        ),
        "SCENARIO_PNL_CONTRIBUTIONS",
    )
    contribution_sum = sum(
        (item.contribution_at_var_scenario_percent for item in p.positions),
        Decimal("0"),
    )
    check(
        abs(contribution_sum - (Decimal("100") if selected else Decimal("0")))
        <= Decimal("0.0001"),
        "CONTRIBUTION_RECONCILIATION_100",
    )
    check(
        all(
            item.real_price_observations + item.synthetic_price_observations == 521
            for item in p.positions
        ),
        "TITLE_HISTORY_LENGTH",
    )

    expected_var_percent = (
        p.portfolio_var_crc / p.portfolio_market_value_crc * Decimal("100")
        if p.portfolio_market_value_crc > 0
        else Decimal("0")
    )
    check(
        abs(p.portfolio_var_percent - expected_var_percent) <= Decimal("0.0000001"),
        "VAR_PERCENT_RECONCILIATION",
    )
    check(
        result.window_end_date is not None
        and result.window_end_date <= result.valuation_date,
        "MARKET_WINDOW_AFTER_CUTOFF",
    )
    check(
        p.var_scenario_lagged_date <= p.var_scenario_date
        and (
            result.window_end_date is not None
            and p.var_scenario_date <= result.window_end_date
        ),
        "SELECTED_SCENARIO_DATES",
    )
    return tuple(issues)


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
    try:
        issues = financial_reconciliation_issues(result)
    except (ArithmeticError, AttributeError, TypeError, ValueError) as exc:
        return CutoffAudit(
            cutoff,
            "RECONCILIATION_ERROR",
            master_cutoff,
            count,
            result.vector_dates_available,
            result.calculated_title_count,
            result.scenario_count,
            real_and_synthetic,
            error_type=type(exc).__name__,
        )
    status = (
        "VAR_GEOMETRY_MISMATCH"
        if not geometry_ok
        else "FINANCIAL_MISMATCH" if issues else "CALCULATED"
    )
    return CutoffAudit(
        cutoff,
        status,
        master_cutoff,
        count,
        result.vector_dates_available,
        result.calculated_title_count,
        result.scenario_count,
        real_and_synthetic,
        finance_issues=issues,
        var_mm=portfolio_var.portfolio_var_crc / Decimal("1000000"),
        exposure_mm=portfolio_var.portfolio_market_value_crc / Decimal("1000000"),
        var_percent=portfolio_var.portfolio_var_percent,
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
        f"conciliacion={'OK' if report.status == 'CALCULATED' else 'PENDIENTE'} "
        f"controles={'|'.join(report.finance_issues) or 'NINGUNO'} "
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
        # Aggregate metrics are only printed locally, never uploaded to GitHub.
        if check.var_mm is not None and check.exposure_mm is not None:
            print(
                f"VE-R LOCAL {check.cutoff.isoformat()}: "
                f"var_mm={check.var_mm:.2f} "
                f"exposicion_mm={check.exposure_mm:.2f} "
                f"var_pct={check.var_percent:.4f}"
            )
    return 0 if all(check.status == "CALCULATED" for check in checks) else 2


if __name__ == "__main__":
    raise SystemExit(main())
