"""AppError hierarchy. Each class maps to an EC-* code per SRS §5.5."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    """Base class for all domain/service errors. Carries an EC-* code."""

    code: str = "EC-INTERNAL_ERROR"

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class ValidationError(AppError):
    code = "EC-VALIDATION_ERROR"


class InvalidPathError(AppError):
    code = "EC-INVALID_PATH"


class InvalidEnumError(AppError):
    code = "EC-INVALID_ENUM"


class CsvMissingColumnError(AppError):
    code = "EC-CSV_MISSING_COLUMN"


class CsvParseError(AppError):
    code = "EC-CSV_PARSE_ERROR"


class FamilyMismatchError(AppError):
    code = "EC-FAMILY_MISMATCH"


class DuplicateNameError(AppError):
    code = "EC-DUPLICATE_NAME"


class NotFoundError(AppError):
    code = "EC-NOT_FOUND"


class RollbackTargetMissingError(AppError):
    code = "EC-ROLLBACK_TARGET_MISSING"


class PdfExtractionFailed(AppError):
    code = "EC-PDF_EXTRACTION_FAILED"


class IOErrorApp(AppError):
    code = "EC-IO_ERROR"


class LocalAiUnavailableError(AppError):
    code = "EC-LOCAL_AI_UNAVAILABLE"
