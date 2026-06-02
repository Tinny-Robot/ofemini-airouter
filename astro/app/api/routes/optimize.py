import time
from fastapi import APIRouter, BackgroundTasks, HTTPException

from app.models.schemas import OptimizeRequest, JobSubmitResponse, JobResponse, ErrorResponse
from app.models.enums import JobStatus
from app.workers.optimize_worker import process_job
from app.core.job_store import job_store_instance

router = APIRouter(tags=["Optimization"])

# Routers are mounted under this prefix in main.py; poll_url must include it.
API_PREFIX = "/api/v1"


@router.post(
    "/optimize",
    response_model=JobSubmitResponse,
    status_code=202,
    summary="Submit an optimization job",
    response_description="The job was accepted and is being processed asynchronously.",
    responses={
        422: {"model": ErrorResponse, "description": "Validation error in the request body."},
    },
)
def create_optimize_job(req: OptimizeRequest, background_tasks: BackgroundTasks):
    """
    Submit a new route + departure-time optimization job.

    The request returns **immediately** with a `job_id` and a `poll_url`. The actual
    computation (routes, weather, risk scoring, explanation) runs in the background.
    Poll `GET /api/v1/optimize/{job_id}` until `status` is `completed` or `failed`.
    """
    job_id = job_store_instance.create()

    background_tasks.add_task(process_job, job_id, req)

    return JobSubmitResponse(
        job_id=job_id,
        status=JobStatus.QUEUED,
        poll_url=f"{API_PREFIX}/optimize/{job_id}",
        created_at=int(time.time()),
    )


@router.get(
    "/optimize/{job_id}",
    response_model=JobResponse,
    summary="Get an optimization job",
    response_description="The current job record, including the result once completed.",
    responses={
        404: {"description": "No job exists with the given id."},
    },
)
def get_optimize_job(job_id: str):
    """
    Poll for the status and result of a previously submitted job.

    - While processing, `status` is `queued` or `processing` and `result` is `null`.
    - On success, `status` is `completed` and `result` holds the recommendation.
    - On failure, `status` is `failed` with `error` and `error_code` populated.
    """
    job = job_store_instance.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    return JobResponse(
        job_id=job.get("job_id"),
        status=job.get("status"),
        created_at=job.get("created_at"),
        completed_at=job.get("completed_at"),
        duration_seconds=job.get("duration_seconds"),
        result=job.get("result"),
        error=job.get("error"),
        error_code=job.get("error_code"),
    )
