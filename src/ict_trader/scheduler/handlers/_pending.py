"""``PendingHandler`` — placeholder for jobs whose engine is not yet wired.

Per ``docs/m2/scheduler_layer_contract.md`` §2.2:

- Some v0 jobs (``session_bias`` / ``orderflow`` / ``daily_review`` /
  ``weekly_review`` / ``cost_report``) have a yaml schedule entry but no
  business handler yet. The S1 wiring registers ``PendingHandler`` for
  each so that schedule registration does not fail-fast on missing wiring.
- ``run`` raises ``JobNotReadyError``. The S2 listener catches this
  exception and translates it to ``status="pending_skip"`` so that the
  alert pipeline does not fire for a known-pending placeholder job.
"""

from __future__ import annotations

from ict_trader.scheduler.types import JobContext, JobNotReadyError, JobResult

__all__ = ["PendingHandler"]


class PendingHandler:
    """Placeholder ``JobHandler`` that always raises ``JobNotReadyError``.

    Constructed with the job name and (optionally) the issue id of the
    downstream owner so the listener / audit trail can show which
    INN-EXEC issue is responsible for swapping the placeholder out.
    """

    def __init__(self, job_name: str, owner_issue: str | None = None) -> None:
        self._job_name = job_name
        self._owner_issue = owner_issue

    @property
    def job_name(self) -> str:
        return self._job_name

    @property
    def owner_issue(self) -> str | None:
        return self._owner_issue

    async def run(self, context: JobContext) -> JobResult:
        del context  # placeholder ignores context per spec
        owner = self._owner_issue or "unassigned"
        raise JobNotReadyError(
            f"job {self._job_name!r} handler pending; owner={owner}",
        )
