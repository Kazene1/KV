"""文章 / 页面管理。发布状态变化会触发后台 Hugo 构建。"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ...services import hugo, posts

router = APIRouter(tags=["admin-posts"])


class PostBody(BaseModel):
    kind: Optional[str] = None
    title: Optional[str] = None
    slug: Optional[str] = None
    summary: Optional[str] = None
    content: Optional[str] = None
    category: Optional[str] = None
    status: Optional[str] = None
    tags: Optional[list[str]] = None
    cover_media_id: Optional[int] = None
    pinned: Optional[bool] = None


class StatusBody(BaseModel):
    status: str = Field(pattern="^(draft|published)$")


class PinBody(BaseModel):
    pinned: bool


def _rebuild(trigger: str) -> None:
    hugo.build_async(trigger)


@router.get("/posts")
def list_posts(
    kind: str = "",
    status: str = "",
    q: str = "",
    tag: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    return posts.list_posts(kind=kind, status=status, query=q, tag=tag, page=page, page_size=page_size)


@router.get("/tags")
def list_tags() -> dict:
    return {"items": posts.tags()}


@router.post("/posts")
def create_post(body: PostBody) -> dict:
    try:
        post = posts.create(body.model_dump(exclude_unset=True))
    except posts.PostError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if post["status"] == "published":
        _rebuild("publish")
    return post


@router.get("/posts/{post_id}")
def get_post(post_id: int) -> dict:
    post = posts.get(post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="文章不存在")
    return post


@router.put("/posts/{post_id}")
def update_post(post_id: int, body: PostBody) -> dict:
    before = posts.get(post_id)
    if before is None:
        raise HTTPException(status_code=404, detail="文章不存在")
    try:
        post = posts.update(post_id, body.model_dump(exclude_unset=True))
    except posts.PostError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if before["status"] == "published" or post["status"] == "published":
        _rebuild("update")
    return post


@router.delete("/posts/{post_id}")
def delete_post(post_id: int) -> dict:
    post = posts.get(post_id)
    if post is None:
        raise HTTPException(status_code=404, detail="文章不存在")
    posts.delete(post_id)
    if post["status"] == "published":
        _rebuild("delete")
    return {"ok": True}


@router.post("/posts/{post_id}/status")
def set_status(post_id: int, body: StatusBody) -> dict:
    try:
        post = posts.set_status(post_id, body.status)
    except posts.PostError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _rebuild("publish" if body.status == "published" else "unpublish")
    return post


@router.post("/posts/{post_id}/pin")
def set_pin(post_id: int, body: PinBody) -> dict:
    try:
        post = posts.set_pinned(post_id, body.pinned)
    except posts.PostError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if post["status"] == "published":
        _rebuild("pin")
    return post
