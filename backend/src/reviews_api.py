from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from src.audit import record
from src.business.profile import PROFILE
from src.contracts import ReviewInput
from src.exports import publish_export
from src.reviews import decide, read_review
from src.runs_api import require_run
from src.security import identity, require_role
from src.settings import JWT_ISSUER
from src.storage import engine

router = APIRouter(prefix="/api/plans")


@router.get("/{run_id}")
def plan(run_id: str, actor=Depends(identity)):
    with engine.connect() as conn:
        run = require_run(conn, run_id, succeeded=True)
        review = read_review(conn, run_id)
    return {"run_id": run_id, "project": PROFILE["title"], "review": review,
            "items": run["result"]["items"]}


@router.post("/{run_id}/review", status_code=201)
def review_plan(run_id: str, payload: ReviewInput, actor=Depends(require_role("reviewer"))):
    with engine.begin() as conn:
        require_run(conn, run_id, succeeded=True)
        review = decide(conn, run_id, actor["email"], payload.decision, payload.note)
        if review is None:
            raise HTTPException(409, "The plan already has a recorded decision; submit a new run")
    return review


@router.get("/{run_id}/export")
def export_plan(run_id: str, actor=Depends(identity)):
    with engine.begin() as conn:
        run = require_run(conn, run_id, succeeded=True)
        review = read_review(conn, run_id)
        if review is None or review["decision"] != "approved":
            raise HTTPException(409, "Approval is required before handoff")
        path, created = publish_export(run_id, run["result"]["items"])
        if created:
            record(conn, actor["email"], "plan_exported", run_id)
    return FileResponse(
        path, media_type="text/csv",
        filename=f"{JWT_ISSUER}-{run_id[:8]}.csv",
        headers={"Cache-Control": "no-store"},
    )
