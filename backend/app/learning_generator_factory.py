"""Choose the learning generator that matches the configured schema version.

The configured schema selects whole-dimension v2 articles or legacy v1 items.
Previously stored v1 versions remain readable regardless of this setting.
"""

from __future__ import annotations

from app.llm import ChatModel


def build_generator(settings, database, graph):
    if not settings.llm_model or not settings.llm_api_key.get_secret_value():
        return None
    schema = (getattr(settings, "learning_schema", "") or "learning.v1").strip().casefold()
    model = ChatModel(settings)
    if schema == "learning.v2":
        from app.learning_generator_v2 import LearningGeneratorV2

        return LearningGeneratorV2(model, database, graph, settings)
    from app.learning_generator import LearningGenerator

    return LearningGenerator(model, database, graph, settings)
