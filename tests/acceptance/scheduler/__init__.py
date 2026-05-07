"""INN-185 — Scheduler S3 acceptance suite.

Five end-to-end scenarios that verify the v0 scheduler stack
(``AsyncIOSchedulerService`` + ``SQLAlchemyJobStore`` + listener set
+ Prometheus metrics + handler dispatch) against a real PostgreSQL
container, per ``docs/m2/scheduler_layer_contract.md`` §10.3 acceptance
for the QA Replay agent.
"""

from __future__ import annotations
