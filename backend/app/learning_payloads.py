"""Schema-version dispatch for stored learning payloads.

v1 payloads stay readable; an unknown schema version fails loudly instead of
being coerced into the wrong model.
"""

from __future__ import annotations

from typing import Any

from app.learning_schemas import SCHEMA_VERSION as LEARNING_V1
from app.learning_schemas import LearningPayload
from app.learning_v2 import SCHEMA_VERSION as LEARNING_V2
from app.learning_v2 import LearningPayloadV2

SUPPORTED_VERSIONS = (LEARNING_V1, LEARNING_V2)


class UnsupportedSchema(ValueError):
    """A stored payload claims a schema this build does not understand."""


def detect(payload: Any) -> str:
    if not isinstance(payload, dict):
        raise UnsupportedSchema("learning payload must be an object")
    version = str(payload.get("schemaVersion") or "").strip()
    return version or LEARNING_V1


def parse(payload: Any) -> LearningPayload | LearningPayloadV2:
    version = detect(payload)
    if version == LEARNING_V1:
        return LearningPayload.model_validate(payload)
    if version == LEARNING_V2:
        return LearningPayloadV2.model_validate(payload)
    raise UnsupportedSchema(f"unsupported learning schema: {version}")


def is_v2(payload: Any) -> bool:
    return detect(payload) == LEARNING_V2
