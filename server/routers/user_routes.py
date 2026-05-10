from __future__ import annotations

import uuid

from fastapi import APIRouter

router = APIRouter()


@router.post("/users/bootstrap")
def bootstrap_user() -> dict[str, str]:
    """Optional: create default user id for mobile — returns new id to store on device."""
    new_id = str(uuid.uuid4())
    return {"user_id": new_id}
