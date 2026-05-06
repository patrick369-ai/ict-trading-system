"""Test-side harnesses owned by ``ict-qa-replay``.

Sub-packages:

* ``tests.harness.bias`` — `BiasBacktestHarness` runner (recorded-LLM-only)
  that drives the four bias engines (``DailyBiasEngine`` / ``WeeklyBiasEngine``
  / ``SessionBiasEngine`` / ``IntradayBiasEngine``) against fixtures stored
  under ``tests/fixtures/bias/`` and gates accuracy at the 80% hard threshold
  locked by ``docs/m2/bias_backtest_harness_contract.md``.
"""
