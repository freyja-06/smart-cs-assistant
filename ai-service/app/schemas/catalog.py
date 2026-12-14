from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CatalogStatus = Literal["pending", "processing", "completed", "failed"]


class CatalogOperationalCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pending: int = Field(ge=0)
    processing: int = Field(ge=0)
    failed: int = Field(ge=0)


class DocumentCatalogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    normalized_file_name: str = Field(min_length=1)
    doc_type: str = Field(min_length=1)
    manufacturer: str | None = None
    brand: str | None = None
    product_model: str | None = None
    product_name: str | None = None
    category: str | None = None
    section_titles: list[str] = Field(default_factory=list)
    total_chunks: int = Field(ge=0)
    indexed_chunks: int = Field(ge=0)
    status: CatalogStatus
    retrieval_ready: bool

    @field_validator(
        "manufacturer",
        "brand",
        "product_model",
        "product_name",
        "category",
        mode="before",
    )
    @classmethod
    def blank_strings_are_null(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_readiness(self):
        if self.indexed_chunks > self.total_chunks:
            raise ValueError("indexed_chunks cannot exceed total_chunks")
        expected = (
            self.status == "completed"
            and self.total_chunks > 0
            and self.indexed_chunks == self.total_chunks
        )
        if self.retrieval_ready != expected:
            raise ValueError("retrieval_ready does not match catalog readiness rules")
        return self


class DocumentCatalogSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(pattern=r"^txid:[0-9]+$")
    generated_at: datetime
    total_documents: int = Field(ge=0)
    retrieval_ready_count: int = Field(ge=0)
    operational_counts: CatalogOperationalCounts
    entries: list[DocumentCatalogEntry]

    @field_validator("generated_at")
    @classmethod
    def generated_at_is_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("generated_at must include timezone information")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_aggregates(self):
        if self.total_documents != len(self.entries):
            raise ValueError("total_documents does not match entries")

        ready_count = sum(entry.retrieval_ready for entry in self.entries)
        if self.retrieval_ready_count != ready_count:
            raise ValueError("retrieval_ready_count does not match entries")

        operational = {
            "pending": sum(entry.status == "pending" for entry in self.entries),
            "processing": sum(entry.status == "processing" for entry in self.entries),
            "failed": sum(entry.status == "failed" for entry in self.entries),
        }
        if self.operational_counts.model_dump() != operational:
            raise ValueError("operational_counts does not match entries")
        return self
