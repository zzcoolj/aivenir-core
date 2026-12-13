"""Validated, non-secret settings used only by KG linear workflows."""
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.config_llm import LinearRuntimeDefaults, OpenRouterLimits

_DEFAULTS = LinearRuntimeDefaults.VALUES

class LinearParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    search_results: int = Field(_DEFAULTS["search_results"], ge=1, le=20, title="Search returns quantity")
    selected_sources: int = Field(_DEFAULTS["selected_sources"], ge=1, le=10, title="How many articles can be read at most for each search?")
    source_chunk_chars: int = Field(_DEFAULTS['source_chunk_chars'], ge=1000, le=48000, title="Maximum character count for each paragraph in the main text")
    source_chunk_overlap: int = Field(_DEFAULTS['source_chunk_overlap'], ge=0, le=2000, title="Number of overlapping characters between adjacent paragraphs in the main text")
    extraction_temperature: float = Field(_DEFAULTS["extraction_temperature"], ge=0, le=1, title="Extract, merge and verify temperature")
    source_judge_temperature: float = Field(_DEFAULTS["source_judge_temperature"], ge=0, le=1, title="Temperature verification of source per segment")
    pipeline_max_tokens: int = Field(_DEFAULTS["pipeline_max_tokens"], ge=256, le=8192, title="Knowledge processing output token limit")
    pipeline_timeout: int = Field(_DEFAULTS["pipeline_timeout"], ge=10, le=600, title="Knowledge processing call timeout (seconds)")
    generation_temperature: float = Field(_DEFAULTS["generation_temperature"], ge=0, le=1, title="Reasoning-generated temperature")
    generation_max_tokens: int = Field(_DEFAULTS["generation_max_tokens"], ge=256, le=8192, title="Reasoning generation output token limit")
    generation_timeout: int = Field(_DEFAULTS["generation_timeout"], ge=10, le=600, title="Reasoning generation call timeout (seconds)")

    @model_validator(mode="after")
    def validate_limits(self):
        if self.source_chunk_overlap >= self.source_chunk_chars:
            raise ValueError("Source chunk overlap must be smaller than the chunk size.")
        if self.selected_sources > self.search_results:
            raise ValueError("The article limit cannot exceed the search result limit.")
        if max(self.pipeline_max_tokens, self.generation_max_tokens) > OpenRouterLimits.MAX_OUTPUT_TOKENS:
            raise ValueError("The output token limit cannot exceed the global limit.")
        return self

    @classmethod
    def defaults(cls):
        return cls.model_validate(LinearRuntimeDefaults.VALUES)

    @classmethod
    def definitions(cls):
        properties = cls.model_json_schema()["properties"]
        defaults = cls.defaults().model_dump()
        return {key: {**spec, "default": defaults[key]} for key, spec in properties.items()}

# These are structural limits, rather than hidden clamps on user settings.
MAX_KG_CANDIDATES = 3
