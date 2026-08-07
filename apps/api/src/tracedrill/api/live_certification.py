from fastapi import APIRouter

from tracedrill.application.live_certification_service import LiveCertificationService
from tracedrill.domain.models import LiveCertificationReport, LiveCertificationRequest

router = APIRouter(prefix="/api/certification/live", tags=["certification"])


@router.post("", response_model=LiveCertificationReport)
async def run_live_certification(request: LiveCertificationRequest) -> LiveCertificationReport:
    """Run the complete fault catalog and prove every result through the connected SigNoz instance."""
    return await LiveCertificationService().execute(request)
