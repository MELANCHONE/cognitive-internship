"""Shared records and errors used by member storage and image algorithms."""

from typing import Any, Literal, TypedDict

Modality = Literal["face", "fingerprint"]


class RecognitionResult(TypedDict):
    status: Literal["matched", "unknown", "invalid"]
    member_id: str | None
    name: str | None
    score: float | None
    metric: str | None
    message: str
    visualization_path: str | None


class RejectedSample(TypedDict):
    path: str
    reason: str


class EnrollmentResult(TypedDict):
    member_id: str
    modality: Modality
    saved_count: int
    rejected: list[RejectedSample]
    message: str


class MemberRecord(TypedDict):
    member_id: str
    name: str
    created_at: str


class TemplateRecord(TypedDict):
    template_id: str
    member_id: str
    name: str
    modality: Modality
    template_path: str
    source_image_path: str
    metadata: dict[str, Any]


class RecognitionError(RuntimeError):
    """An operational failure, distinct from an unknown identity."""


class ModelLoadError(RecognitionError):
    pass


class GalleryEmptyError(RecognitionError):
    pass


class StorageError(RecognitionError):
    pass


class InvalidImageError(ValueError):
    pass


class AlgorithmNotReadyError(RecognitionError):
    pass


class AlgorithmContractError(RecognitionError):
    pass
