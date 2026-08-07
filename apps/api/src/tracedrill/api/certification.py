from fastapi import APIRouter

from tracedrill.api.dependencies import certification_service
from tracedrill.domain.models import CertificationReport, CertificationRequest

router = APIRouter(prefix="/api/certification", tags=["certification"])


@router.post("", response_model=CertificationReport)
async def run_certification(request: CertificationRequest) -> CertificationReport:
    """Run the entire fault catalog against the vulnerable and hardened policies."""
    return await certification_service.execute(request)
