"""Assembly validation endpoint."""

from fastapi import APIRouter

from app.models.assembly import ValidateAssemblyRequest, ValidateAssemblyResponse
from app.services.simulation_service import validate_assembly

router = APIRouter(prefix="/assembly", tags=["assembly"])


@router.post(
    "/validate",
    response_model=ValidateAssemblyResponse,
    summary="Validate assembly without executing it",
)
def validate(request: ValidateAssemblyRequest) -> ValidateAssemblyResponse:
    """Assemble the source. Invalid programs return ``valid = false`` with diagnostics."""
    return validate_assembly(request.source)
