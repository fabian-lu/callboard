"""REST endpoints for per-paper projects, Bayesian venue posteriors and publication strategies."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from . import projects
from .auth import require_user
from .external import SHAPE_ERRORS, malformed
from .models import ProjectCandidatePatch, ProjectCreate, ProjectDiscoverIn, ProjectPatch
from .security import rate_limit

router = APIRouter(tags=["projects"])


@router.get("/api/me/projects", summary="List the signed-in user's paper projects")
def list_my_projects(user: dict = Depends(require_user)):
    return projects.list_projects(user)


@router.post("/api/me/projects", status_code=201, summary="Create a paper project")
def create_my_project(body: ProjectCreate, response: Response, user: dict = Depends(require_user)):
    response.status_code = 201
    return projects.create_project(user, body.model_dump(mode="json", exclude_unset=True))


@router.get("/api/me/projects/{pid}", summary="Full project workspace with Bayesian posteriors and strategies")
def get_my_project(pid: str, user: dict = Depends(require_user)):
    return projects.get_project(user, pid)


@router.patch("/api/me/projects/{pid}", summary="Update manuscript details, stage, rubric or strategy weights")
def patch_my_project(pid: str, body: ProjectPatch, user: dict = Depends(require_user)):
    return projects.patch_project(user, pid, body.model_dump(mode="json", exclude_unset=True))


@router.delete("/api/me/projects/{pid}", summary="Delete a paper project")
def delete_my_project(pid: str, user: dict = Depends(require_user)):
    projects.delete_project(user, pid)
    return {"ok": True}


@router.post("/api/me/projects/{pid}/discover", summary="Search OpenAlex for candidate venues and update posteriors")
async def discover_for_project(pid: str, body: ProjectDiscoverIn, user: dict = Depends(require_user)):
    rate_limit(f"recommend:{user['id']}", 30, 3600, "You asked for many recommendations; please try again in an hour.")
    try:
        return await projects.discover_candidates(user, pid, body.model_dump(mode="json", exclude_unset=True))
    except SHAPE_ERRORS as e:
        raise malformed("OpenAlex", e)


@router.put("/api/me/projects/{pid}/candidates/{key_or_vid:path}",
            summary="Add a catalogue venue to a project or update its scope-fit / strategy role / note")
def put_project_candidate(pid: str, key_or_vid: str, body: ProjectCandidatePatch, user: dict = Depends(require_user)):
    return projects.upsert_candidate(user, pid, key_or_vid, body.model_dump(mode="json", exclude_unset=True))


@router.delete("/api/me/projects/{pid}/candidates/{key_or_vid:path}", summary="Remove a candidate venue from a project")
def delete_project_candidate(pid: str, key_or_vid: str, user: dict = Depends(require_user)):
    return projects.remove_candidate(user, pid, key_or_vid)
