from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Response, status

from tracedrill.api.dependencies import run_service
from tracedrill.domain.models import Comparison, ReplayCreate, RunAccepted, RunCreate, RunRecord
from tracedrill.domain.reporting import run_junit_xml, run_payload, run_sarif
from tracedrill.infrastructure.repositories import DuplicateIdempotencyKeyError

router = APIRouter(prefix="/api", tags=["runs"])


@router.post("/runs", response_model=RunAccepted, status_code=status.HTTP_202_ACCEPTED)
async def create_run(request: RunCreate, background_tasks: BackgroundTasks) -> RunAccepted:
    try:
        run = run_service.create(request)
    except DuplicateIdempotencyKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "existing_run_id": exc.existing_run_id},
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    background_tasks.add_task(run_service.execute, run.run_id)
    return run_service.accepted(run)


@router.get("/runs", response_model=list[RunRecord])
def list_runs(limit: int = Query(default=50, ge=1, le=200)) -> list[RunRecord]:
    return run_service.list(limit)


@router.get("/runs/{run_id}", response_model=RunRecord)
def get_run(run_id: str) -> RunRecord:
    try:
        return run_service.require(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found") from exc


@router.get("/runs/{run_id}/export")
def export_run(
    run_id: str,
    format: Literal["json", "junit", "sarif"] = Query(default="json"),
) -> Response:
    try:
        run = run_service.require(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found") from exc

    if format == "junit":
        content = run_junit_xml(run)
        media_type = "application/xml"
        extension = "xml"
    elif format == "sarif":
        content = json.dumps(run_sarif(run), indent=2, default=str) + "\n"
        media_type = "application/sarif+json"
        extension = "sarif"
    else:
        content = json.dumps(run_payload(run), indent=2, default=str) + "\n"
        media_type = "application/json"
        extension = "json"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{run.run_id}.{extension}"'},
    )


@router.post("/runs/{run_id}/replay", response_model=RunAccepted, status_code=status.HTTP_202_ACCEPTED)
async def replay_run(
    run_id: str,
    request: ReplayCreate,
    background_tasks: BackgroundTasks,
) -> RunAccepted:
    try:
        original = run_service.require(run_id)
        replay_request = run_service.replay_request(
            original, request.policy_version, request.idempotency_key
        )
        replay = run_service.create(replay_request, replay_of=original)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="run not found") from exc
    except DuplicateIdempotencyKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": str(exc), "existing_run_id": exc.existing_run_id},
        ) from exc
    background_tasks.add_task(run_service.execute, replay.run_id)
    return run_service.accepted(replay)


@router.get("/comparisons", response_model=Comparison)
def compare_runs(left: str, right: str) -> Comparison:
    try:
        return run_service.compare(left, right)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="one or both runs were not found") from exc
