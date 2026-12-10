"""Regression tests for invalid and compact numeric dates in institutional masters.

These fixtures are synthetic and contain no institutional portfolio positions.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import openpyxl
import pytest
import xlrd

from aip.product.configured.readers.institutional_portfolio_master_reader import (
    InstitutionalPortfolioMasterReader,
)
from aip.product.configured.adapters.configured_portfolio_provider import (
    ConfiguredPortfolioProvider,
)
from aip.product.configured.configuration.configured_source_config import (
    ConfiguredSourceConfig,
    FolderWatchSourceConfig,
)
from aip.product.demo.configuration.demo_config import DemoConfig


@pytest.mark.parametrize(
    ("raw", "expected"),
    (
        (20261130, date(2026, 11, 30)),
        (20261130.0, date(2026, 11, 30)),
        (date(2026, 11, 30), date(2026, 11, 30)),
        ("30/11/2026", date(2026, 11, 30)),
        (999999999, None),
        (20261301, None),
        (20260230, None),
        (float("inf"), None),
        (float("nan"), None),
    ),
)
def test_master_numeric_date_is_validated_without_overflow(raw, expected):
    reader = InstitutionalPortfolioMasterReader()
    assert reader._parse_date(raw) == expected


def test_regular_excel_serial_date_is_still_recognized():
    reader = InstitutionalPortfolioMasterReader()
    serial = (date(2026, 11, 30) - date(1899, 12, 30)).days
    assert reader._parse_date(serial) == date(2026, 11, 30)


def test_out_of_range_xls_date_cell_does_not_abort_entire_row():
    sheet = SimpleNamespace(
        nrows=1,
        ncols=2,
        book=SimpleNamespace(datemode=0),
        cell=lambda _row, col: SimpleNamespace(
            ctype=xlrd.XL_CELL_DATE if col == 0 else xlrd.XL_CELL_TEXT,
            value=999999999 if col == 0 else "SYNTHETIC-ISIN",
        ),
    )
    assert InstitutionalPortfolioMasterReader()._read_xls_sheet(sheet) == [[None, "SYNTHETIC-ISIN"]]


def test_realistic_synthetic_xlsx_master_with_compact_numeric_maturity(tmp_path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Maestro"
    sheet.append(["Resumen sintetico", ""])
    sheet.append(["", ""])
    sheet.append(
        [
            "ISIN",
            "Emisor",
            "Instrumento",
            "Moneda",
            "Nominal",
            "Valor de Mercado",
            "Valor en Libros",
            "Fecha de Vencimiento",
        ]
    )
    sheet.append(["CR-TEST-001", "EMISOR PRUEBA", "Bono", "CRC", 1000, 1010, 1005, 20261130])
    sheet.append(["CR-TEST-002", "EMISOR PRUEBA", "Bono", "CRC", 2000, 2020, 2010, 999999999])
    path = tmp_path / "synthetic_30-11-2026.xlsx"
    workbook.save(path)
    result = InstitutionalPortfolioMasterReader().read(
        path, valuation_date_override=date(2026, 11, 30)
    )
    assert len(result.normalized_positions) == 2
    by_isin = {row["isin"]: row for row in result.normalized_positions}
    assert by_isin["CR-TEST-001"]["maturity_date"] == date(2026, 11, 30)
    assert by_isin["CR-TEST-002"]["maturity_date"] is None


@pytest.mark.parametrize("cutoff", (date(2026, 10, 31), date(2026, 11, 30)))
def test_configured_portfolio_still_loads_synthetic_master_for_october_and_november(
    tmp_path, cutoff
):
    """Exercise the actual configured portfolio reader, not just date parsing."""
    root = tmp_path / "institutional"
    path = (
        root
        / "Inversiones"
        / str(cutoff.year)
        / "maestro"
        / ("octubre" if cutoff.month == 10 else "noviembre")
        / cutoff.strftime("%d-%m-%Y.xlsx")
    )
    path.parent.mkdir(parents=True)
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Maestro"
    sheet.append(["Resumen sintetico", ""])
    sheet.append(["", ""])
    sheet.append(
        [
            "ISIN",
            "Emisor",
            "Instrumento",
            "Moneda",
            "Nominal",
            "Valor de Mercado",
            "Valor en Libros",
            "Fecha de Vencimiento",
        ]
    )
    sheet.append(
        ["CR-TEST-001", "EMISOR PRUEBA", "Bono", "CRC", 1000, 1010, 1005, 20271130]
    )
    sheet.append(
        ["CR-TEST-002", "EMISOR PRUEBA", "Bono", "CRC", 2000, 2020, 2010, 999999999]
    )
    workbook.save(path)
    config = DemoConfig(
        execution_mode="CONFIGURED", demo_mode_enabled=False, data_cutoff_date=cutoff
    )
    sources = ConfiguredSourceConfig(
        folder_watch=FolderWatchSourceConfig(enabled=True, portfolio_root=str(root))
    )
    result = ConfiguredPortfolioProvider(config, sources).get_portfolio()
    assert result["valuation_date"] == cutoff.isoformat()
    assert len(result["positions"]) == 2
    assert all(p["market_value_crc"] > 0 for p in result["positions"])
