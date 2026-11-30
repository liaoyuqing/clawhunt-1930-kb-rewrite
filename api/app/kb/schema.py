"""JSON Schema + typed model for the KB rewrite gateway output.

The gateway (S5-GW) is expected to return a JSON object of the shape
{"standalone_question": str, "keywords": [str]}.  Every payload is validated
against REWRITE_SCHEMA (JSON Schema draft 2020-12) before it is used; a payload
that fails validation makes the caller fall back to the original question.
"""
from __future__ import annotations

from typing import Any, Dict, List

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, field_validator

# JSON Schema for the gateway output.  additionalProperties is false so a
# payload carrying extra fields (for example a stray reason) is rejected.
REWRITE_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://clawhunt.local/schemas/kb-rewrite-output.schema.json",
    "title": "KBRewriteOutput",
    "type": "object",
    "additionalProperties": False,
    "required": ["standalone_question", "keywords"],
    "properties": {
        "standalone_question": {
            "type": "string",
            "minLength": 2,
            "maxLength": 200,
            "description": "指代补全后的独立问题，2-200 码点。",
        },
        "keywords": {
            "type": "array",
            "minItems": 1,
            "maxItems": 8,
            "uniqueItems": True,
            "items": {"type": "string", "minLength": 1, "maxLength": 20},
            "description": "检索用关键词，1-8 个、去重、每个 1-20 码点。",
        },
    },
}


class SchemaValidationError(ValueError):
    """Raised when a gateway payload fails JSON Schema validation."""


class RewriteOutput(BaseModel):
    """Typed, validated view of the gateway payload."""

    model_config = ConfigDict(extra="forbid")

    standalone_question: str = Field(..., min_length=2, max_length=200)
    keywords: List[str] = Field(..., min_length=1, max_length=8)

    @field_validator("keywords")
    @classmethod
    def _check_keywords(cls, value: List[str]) -> List[str]:
        if len(set(value)) != len(value):
            raise ValueError("keywords 必须去重")
        for keyword in value:
            if not 1 <= len(keyword) <= 20:
                raise ValueError("keywords 每一项须为 1-20 码点: " + repr(keyword))
        return value


def validate_rewrite_output(payload: Any) -> RewriteOutput:
    """Validate payload against the JSON Schema and return the typed model.

    Raises SchemaValidationError when the payload is not a conforming JSON
    object.
    """
    validator = Draft202012Validator(REWRITE_SCHEMA)
    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        raise SchemaValidationError(
            "JSON Schema 校验失败: " + "; ".join(
                "路径 " + "/".join(str(p) for p in e.path) + " -> " + e.message
                for e in errors[:3]
            )
        )
    return RewriteOutput.model_validate(payload)
