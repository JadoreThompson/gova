from pydantic import BaseModel


class ActionResult(BaseModel):
    performed: bool
    success: bool
    error_msg: str | None = None
