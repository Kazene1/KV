"""评论审核。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ...services import comments

router = APIRouter(tags=["admin-comments"])


class StatusBody(BaseModel):
    status: str = Field(pattern="^(pending|approved|spam)$")


class BulkBody(BaseModel):
    action: str = Field(pattern="^(approve|spam|pending|delete)$")
    ids: list[int]


@router.get("/comments")
def list_comments(status: str = "", q: str = "", page: int = 1, page_size: int = 20) -> dict:
    return comments.admin_list(status=status, query=q, page=page, page_size=page_size)


@router.post("/comments/{comment_id}/status")
def set_status(comment_id: int, body: StatusBody) -> dict:
    try:
        return comments.set_status(comment_id, body.status)
    except comments.CommentError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/comments/{comment_id}")
def delete_comment(comment_id: int) -> dict:
    comments.delete(comment_id)
    return {"ok": True}


@router.post("/comments/bulk")
def bulk(body: BulkBody) -> dict:
    try:
        return {"affected": comments.bulk(body.action, body.ids)}
    except comments.CommentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
