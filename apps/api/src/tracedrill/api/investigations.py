from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from tracedrill.api.dependencies import investigation_service, run_service
from tracedrill.domain.models import IncidentReport

router = APIRouter(prefix="/api/runs/{run_id}", tags=["investigations"])


@router.post("/investigate", response_model=IncidentReport)
async def investigate(run_id: str) -> IncidentReport:
    try:
        run = run_service.require(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found") from exc
    return await investigation_service.investigate(run)


@router.get("/investigation", response_model=IncidentReport)
def get_investigation(run_id: str) -> IncidentReport:
    report = run_service.repository.get_report(run_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="investigation not found")
    return report
