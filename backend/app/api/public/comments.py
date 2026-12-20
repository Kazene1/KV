"""评论区接口：Hugo 站点上的 ``comments.js`` 调用。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ...core import http as http_core
from ...core import ips, limits
from ...services import comments

router = APIRouter(tags=["public-comments"])


class CommentBody(BaseModel):
    post: str = Field(min_length=1, max_length=120)
    author: str = Field(min_length=1, max_length=40)
    body: str = Field(min_length=1, max_length=2000)
    email: str = Field(default="", max_length=120)
    website: str = Field(default="", max_length=200)


@router.get("/api/comments")
def list_comments(
    post: str = Query(min_length=1, max_length=120),
    page: int = Query(default=1, ge=1, le=500),
    page_size: int | None = Query(default=None, ge=1, le=50),
) -> dict:
    return comments.public_list(post, page=page, page_size=page_size)


@router.post("/api/comments", dependencies=[Depends(http_core.require_same_origin)])
def create_comment(body: CommentBody, request: Request) -> dict:
    ip = ips.client_ip(request)
    try:
        return comments.create(body.model_dump(), ip)
    except limits.RateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except comments.CommentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
