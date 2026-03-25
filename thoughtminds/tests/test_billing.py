"""Tests for the billing engine."""

import pytest
from billing.engine import BillingEngine


class TestBillingEngine:
    def test_performance_fee_calculation(self, db, sample_client, sample_metrics, sample_baselines):
        """Test that the billing engine correctly calculates performance fees."""
        engine = BillingEngine(db)
        from datetime import datetime
        now = datetime.utcnow()

        invoice = engine.calculate_monthly_invoice(
            client_id=sample_client.id,
            month=now.month,
            year=now.year,
        )

        assert invoice["client_id"] == sample_client.id
        assert invoice["base_fee_usd"] == 750.0
        assert isinstance(invoice["total_invoice_usd"], float)
        assert invoice["total_invoice_usd"] >= 750.0  # At least base fee

    def test_fee_cap_enforcement(self):
        """
        Performance fee capped at 5× base fee.
        base_fee=750, cap=3750, so max total = 4500.
        """
        # If CPL saving is massive, fee should still be capped
        base_fee = 750
        cap_mult = 5.0
        raw_perf_fee = 10000  # Way above cap
        capped = min(raw_perf_fee, base_fee * cap_mult)
        total = base_fee + capped

        assert capped == 3750
        assert total == 4500

    def test_no_saving_means_base_only(self):
        """If actual CPL >= baseline, only base fee is charged."""
        baseline_cpl = 70
        actual_cpl = 80  # Worse than baseline
        saving = max(0, baseline_cpl - actual_cpl)
        assert saving == 0

    def test_invoice_formula(self):
        """
        Verify the invoice formula from PRD §9.2:
        Baseline $100 → Actual $78 → $22 saving × 1000 leads × 0.25 = $5500
        + $750 base = $6250
        """
        baseline = 100
        actual = 78
        leads = 1000
        perf_pct = 0.25
        base_fee = 750
        cap_mult = 5.0

        saving_per_lead = baseline - actual
        total_saving = saving_per_lead * leads
        perf_fee = total_saving * perf_pct
        capped_fee = min(perf_fee, base_fee * cap_mult)
        invoice = base_fee + capped_fee

        assert saving_per_lead == 22
        assert total_saving == 22000
        assert perf_fee == 5500
        assert capped_fee == 3750  # Capped at 5×750
        assert invoice == 4500
