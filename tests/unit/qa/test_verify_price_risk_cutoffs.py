"""Synthetic regression for the read-only October/November VeR diagnostic."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from aip.product.configured.adapters.configured_portfolio_provider import (
    ConfiguredPortfolioProvider,
)
from aip.product.configured.services.configured_portfolio_var_service import (
    ConfiguredPortfolioVaRService,
)
from scripts.qa.verify_price_risk_cutoffs import (
    CUTOFFS,
    audit_cutoff,
    financial_reconciliation_issues,
    summarize,
)


def make_financial_result(cutoff: date):
    """Fully synthetic, internally consistent selected historical scenario."""
    market_value = Decimal("10000")
    selected_pnl = Decimal("-3")
    scenarios = tuple([Decimal("-4")] * 24 + [selected_pnl] + [Decimal("-2")] * 475)
    position = SimpleNamespace(
        real_price_observations=500,
        synthetic_price_observations=21,
        market_value_crc=market_value,
        pnl_at_portfolio_var_scenario_crc=selected_pnl,
        contribution_at_var_scenario_percent=Decimal("100"),
    )
    portfolio_var = SimpleNamespace(
        positions=(position,),
        scenario_count=500,
        scenario_pnl_crc=scenarios,
        var_rank=25,
        confidence_level=Decimal("0.95"),
        percentile=Decimal("0.05"),
        var_scenario_number=25,
        var_scenario_lagged_date=cutoff - timedelta(days=22),
        var_scenario_date=cutoff - timedelta(days=1),
        selected_scenario_pnl_crc=selected_pnl,
        portfolio_var_crc=Decimal("3"),
        portfolio_market_value_crc=market_value,
        portfolio_var_percent=Decimal("0.03"),
    )
    return SimpleNamespace(
        status="CALCULATED",
        valuation_date=cutoff,
        source_position_count=1,
        eligible_position_count=1,
        policy_excluded_position_count=0,
        grouped_title_count=1,
        calculated_title_count=1,
        excluded_title_count=0,
        source_market_value_crc=market_value,
        eligible_market_value_crc=market_value,
        policy_excluded_market_value_crc=Decimal("0"),
        calculated_market_value_crc=market_value,
        excluded_market_value_crc=Decimal("0"),
        coverage_percent=Decimal("100"),
        vector_dates_available=530,
        window_end_date=cutoff,
        required_prices=521,
        horizon_observations=21,
        scenario_count=500,
        portfolio_var=portfolio_var,
    )


class SyntheticFactory:
    def __init__(
        self, *, fallback: bool = False, failing: bool = False, no_var: bool = False
    ) -> None:
        self.cutoff = CUTOFFS[0]
        self.fallback = fallback
        self.failing = failing
        self.no_var = no_var
        self.var_calls = 0
        self.container = self

    def set_data_cutoff_date(self, cutoff: date) -> None:
        self.cutoff = cutoff

    def resolve(self, service_type):
        if service_type is ConfiguredPortfolioProvider:
            return self
        if service_type is ConfiguredPortfolioVaRService:
            return self
        raise AssertionError("unexpected dependency")

    def get_portfolio(self):
        if self.failing:
            raise OverflowError("private/institutional/folder/2026.xlsx")
        source_date = CUTOFFS[0] if self.fallback else self.cutoff
        return {
            "portfolio_master": {"valuation_date": source_date.isoformat()},
            "positions": [{"synthetic": True}],
            "valuation_date": source_date.isoformat(),
        }

    def calculate(self, *, portfolio, force_refresh):
        self.var_calls += 1
        assert force_refresh
        if self.no_var:
            return SimpleNamespace(
                portfolio_var=None,
                vector_dates_available=340,
                calculated_title_count=0,
                scenario_count=0,
            )
        return make_financial_result(self.cutoff)


def test_october_and_november_using_existing_configured_provider_contract():
    factory = SyntheticFactory()
    for cutoff in CUTOFFS:
        report = audit_cutoff(factory, cutoff)
        assert report.status == "CALCULATED"
        assert report.master_cutoff == cutoff
        assert report.scenarios == 500
        assert report.observation_count_valid
    assert factory.var_calls == 2


def test_prior_month_source_cannot_be_certified_as_november():
    factory = SyntheticFactory(fallback=True)
    report = audit_cutoff(factory, CUTOFFS[1])
    assert report.status == "MASTER_CUTOFF_MISMATCH"
    assert report.master_cutoff == CUTOFFS[0]
    assert factory.var_calls == 0


def test_master_exception_is_redacted():
    factory = SyntheticFactory(failing=True)
    report = audit_cutoff(factory, CUTOFFS[1])
    assert report.status == "MASTER_ERROR"
    assert report.error_type == "OverflowError"
    assert "private/" not in summarize(report)


def test_no_real_var_result_is_not_labeled_calculated():
    report = audit_cutoff(SyntheticFactory(no_var=True), CUTOFFS[1])
    assert report.status == "VAR_NOT_CALCULATED"
    assert report.available_vector_dates == 340
    assert report.scenarios == 0


def test_financial_reconciliation_checks_realistic_synthetic_result():
    result = make_financial_result(CUTOFFS[1])
    assert financial_reconciliation_issues(result) == ()


@pytest.mark.parametrize(
    ("mutation", "code"),
    (
        ("contributions", "CONTRIBUTION_RECONCILIATION_100"),
        ("scenario_rank", "SELECTED_SCENARIO_RANK"),
        ("var_amount", "PORTFOLIO_VAR_AMOUNT"),
        ("exposure", "VAR_EXPOSURE"),
        ("source_position_count", "SOURCE_POSITION_COUNTS"),
        ("coverage", "HISTORICAL_COVERAGE"),
        ("scenario_number", "SELECTED_SCENARIO_INDEX"),
    ),
)
def test_financial_reconciliation_rejects_inconsistent_metrics(mutation, code):
    result = make_financial_result(CUTOFFS[1])
    p = result.portfolio_var
    if mutation == "contributions":
        p.positions[0].contribution_at_var_scenario_percent = Decimal("99")
    elif mutation == "scenario_rank":
        p.selected_scenario_pnl_crc = Decimal("-2")
    elif mutation == "var_amount":
        p.portfolio_var_crc = Decimal("5")
    elif mutation == "exposure":
        result.calculated_market_value_crc = Decimal("10010")
    elif mutation == "source_position_count":
        result.source_position_count = 2
    elif mutation == "coverage":
        result.coverage_percent = Decimal("99")
    elif mutation == "scenario_number":
        p.var_scenario_number = 27
    assert code in financial_reconciliation_issues(result)


def test_mixed_positive_negative_contributions_reconcile():
    result = make_financial_result(CUTOFFS[1])
    p = result.portfolio_var
    p.positions = (
        SimpleNamespace(
            real_price_observations=500,
            synthetic_price_observations=21,
            market_value_crc=Decimal("8000"),
            pnl_at_portfolio_var_scenario_crc=Decimal("-4"),
            contribution_at_var_scenario_percent=Decimal("400") / Decimal("3"),
        ),
        SimpleNamespace(
            real_price_observations=500,
            synthetic_price_observations=21,
            market_value_crc=Decimal("2000"),
            pnl_at_portfolio_var_scenario_crc=Decimal("1"),
            contribution_at_var_scenario_percent=-Decimal("100") / Decimal("3"),
        ),
    )
    result.calculated_title_count = 2
    result.grouped_title_count = 2
    assert financial_reconciliation_issues(result) == ()


def test_local_diagnostic_flags_financial_mismatch_without_sensitive_details():
    factory = SyntheticFactory()
    original_calculate = factory.calculate

    def bad_calculate(*, portfolio, force_refresh):
        result = original_calculate(portfolio=portfolio, force_refresh=force_refresh)
        result.portfolio_var.positions[0].contribution_at_var_scenario_percent = Decimal(
            "97"
        )
        return result

    factory.calculate = bad_calculate
    audit = audit_cutoff(factory, CUTOFFS[1])
    assert audit.status == "FINANCIAL_MISMATCH"
    assert "CONTRIBUTION_RECONCILIATION_100" in audit.finance_issues
    assert "private/" not in summarize(audit)
