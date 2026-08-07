from tracedrill.application.certification_service import CertificationService
from tracedrill.application.demo_service import DemoStoryService
from tracedrill.application.investigation_service import InvestigationService
from tracedrill.application.run_service import RunService

run_service = RunService()
investigation_service = InvestigationService(run_service.repository)

demo_story_service = DemoStoryService(run_service, investigation_service)

certification_service = CertificationService(run_service)
