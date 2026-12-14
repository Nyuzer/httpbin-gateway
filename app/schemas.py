from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class GetResponse(BaseModel):
    """Upstream's answer to GET /get plus `patched`. Unknown fields are passed through."""

    model_config = ConfigDict(extra="allow")

    args: dict[str, str | list[str]]
    headers: dict[str, str]
    origin: str
    url: str
    patched: Literal[True] = True


class PostResponse(BaseModel):
    """The part of upstream's answer to POST /post that we return."""

    # httpbin echoes a JSON body in `json`; its own `form` is filled only by HTML forms.
    form: JsonValue = Field(validation_alias="json")
    origin: str


class ErrorResponse(BaseModel):
    detail: str
