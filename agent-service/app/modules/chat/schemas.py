from uuid import UUID
from pydantic import BaseModel, Field
from app.common.schemas import BaseSchema
from typing import Any

class ChatRequest(BaseSchema):
    thread_id : UUID
    message: str | None = Field(default=None, min_length=1)
    decision: dict[str, Any] | None = None