"""Public website reads. No writes, task scheduling or provider calls."""
import logging
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.config import settings
from app.db.base import get_db
from app.models.public_linear import CaseList, PublicCase, PublicCaseSummary, VersionList, CheckList
from app.services.public_linear import (published_project, version_info, lineage, public_snapshot,
                                        watcher_state, check_info, public_runs)

class PublicReadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        async def safe_read(request):
            try:
                return await handler(request)
            except (HTTPException, RequestValidationError):
                raise
            except Exception:
                logging.getLogger(__name__).exception('Public case read failed')
                return JSONResponse(status_code=503, content={'detail': 'Public case unavailable'},
                                    headers={'Cache-Control': 'no-store'})
        return safe_read


router = APIRouter(prefix='/public/linear-cases', tags=['Public linear cases'], route_class=PublicReadRoute)


def no_cache(response: Response):
    response.headers['Cache-Control'] = 'no-store'


def summary(slug, project, version):
    return PublicCaseSummary(slug=slug, title=project.name, current_version=version_info(version))


@router.get('', response_model=CaseList)
def list_cases(response: Response, db: Session = Depends(get_db)):
    no_cache(response)
    cases = []
    for slug in sorted(settings.PUBLIC_LINEAR_CASES):
        try:
            project, version = published_project(db, slug)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            continue
        cases.append(summary(slug, project, version))
    return CaseList(cases=cases)


def detail(db, slug, project, current, selected):
    return PublicCase(**summary(slug, project, current).model_dump(), selected_version=version_info(selected),
                      **public_snapshot(selected), watcher=watcher_state(db, project))


@router.get('/{slug}', response_model=PublicCase)
def get_case(slug: str, response: Response, db: Session = Depends(get_db)):
    no_cache(response)
    project, version = published_project(db, slug)
    return detail(db, slug, project, version, version)


@router.get('/{slug}/versions', response_model=VersionList)
def versions(slug: str, response: Response, before: str | None = None,
             limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)):
    no_cache(response)
    project, current = published_project(db, slug)
    items = iter(lineage(db, project, current))
    if before:
        if not any(v.id == before for v in items):
            raise HTTPException(404, 'Version cursor not found')
    page = []
    for version in items:
        page.append(version)
        if len(page) > limit:
            break
    return VersionList(versions=[version_info(v) for v in page[:limit]],
                       next_before=page[limit-1].id if len(page) > limit else None)


@router.get('/{slug}/versions/{version_id}', response_model=PublicCase)
def get_version(slug: str, version_id: str, response: Response, db: Session = Depends(get_db)):
    no_cache(response)
    project, current = published_project(db, slug)
    version = next((v for v in lineage(db, project, current) if v.id == version_id), None)
    if version is None:
        raise HTTPException(404, 'Public version not found')
    return detail(db, slug, project, current, version)


@router.get('/{slug}/checks', response_model=CheckList)
def checks(slug: str, response: Response, limit: int = Query(20, ge=1, le=50),
           offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    no_cache(response)
    project, _ = published_project(db, slug)
    runs = public_runs(db, project)[offset:offset+limit+1]
    return CheckList(checks=[check_info(r) for r in runs[:limit]],
                     next_offset=offset+limit if len(runs)>limit else None)
