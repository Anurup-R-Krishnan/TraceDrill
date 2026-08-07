from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from tracedrill.api.dependencies import demo_story_service, run_service
from tracedrill.domain.models import DemoStory, DemoStoryRequest
from tracedrill.settings import get_settings

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/reset")
def reset_demo() -> dict[str, str]:
    if not get_settings().demo_reset_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="demo reset is disabled")
    run_service.repository.reset()
    return {"status": "reset"}


@router.post("/story", response_model=DemoStory)
async def run_demo_story(request: DemoStoryRequest) -> DemoStory:
    """Run the complete deterministic story used in the judge demonstration."""
    return await demo_story_service.execute(request)
