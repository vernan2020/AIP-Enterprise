"""Synthetic regression for the read-only October/November VeR diagnostic."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from aip.product.configured.adapters.configured_portfolio_provider import (
    ConfiguredPortfolioProvider,
)
from aip.product.configured.services.configured_portfolio_var_service import (
    ConfiguredPortfolioVaRService,
)
from scripts.qa.verify_price_risk_cutoffs import (
    CUTOFFS,
    audit_cutoff,
    summarize,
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
        position = SimpleNamespace(
            real_price_observations=500, synthetic_price_observations=21
        )
        return SimpleNamespace(
            portfolio_var=SimpleNamespace(positions=[position], scenario_count=500),
            required_prices=521,
            horizon_observations=21,
            scenario_count=500,
            vector_dates_available=530,
            calculated_title_count=1,
        )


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
