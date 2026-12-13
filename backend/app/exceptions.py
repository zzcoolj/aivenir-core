"""
Custom exception and error handling
"""

from typing import Any, Dict, Optional
from fastapi import HTTPException, status


# ============================================================================
# Definition of error code
# ============================================================================

class ErrorCode:
    """Unified error code"""

    # General error (1xxx)
    INTERNAL_ERROR = "ERR_1000"
    VALIDATION_ERROR = "ERR_1001"
    NOT_FOUND = "ERR_1002"
    ALREADY_EXISTS = "ERR_1003"
    UNAUTHORIZED = "ERR_1004"
    FORBIDDEN = "ERR_1005"

    # Project related (2xxx)
    PROJECT_NOT_FOUND = "ERR_2001"
    PROJECT_CREATION_FAILED = "ERR_2002"
    PROJECT_UPDATE_FAILED = "ERR_2003"
    PROJECT_DELETE_FAILED = "ERR_2004"

    # Stakeholders (3xxx)
    STAKEHOLDER_NOT_FOUND = "ERR_3001"
    STAKEHOLDER_INVALID_DATA = "ERR_3002"

    # Related to the end (4xxx)
    END_STATE_NOT_FOUND = "ERR_4001"
    END_STATE_GENERATION_FAILED = "ERR_4002"
    END_STATE_PROBABILITY_INVALID = "ERR_4003"

    # Node related (5xxx)
    NODE_NOT_FOUND = "ERR_5001"
    NODE_CREATION_FAILED = "ERR_5002"
    NODE_UPDATE_FAILED = "ERR_5003"

    # Path related (6xxx)
    PATH_NOT_FOUND = "ERR_6001"
    PATH_GENERATION_FAILED = "ERR_6002"

    # Related to LLM (7xxx)
    LLM_TIMEOUT = "ERR_7001"
    LLM_RATE_LIMIT = "ERR_7002"
    LLM_INVALID_RESPONSE = "ERR_7003"
    LLM_API_ERROR = "ERR_7004"

    # Database related (8xxx)
    DATABASE_ERROR = "ERR_8001"
    DATABASE_CONNECTION_FAILED = "ERR_8002"

    # Simulation/Reasoning related (9xxx)
    SIMULATION_NOT_FOUND = "ERR_9001"


# ============================================================================
# Custom exception base class
# ============================================================================

class AivenirException(HTTPException):
    """Aivenir Custom Exception Class"""

    def __init__(
        self,
        status_code: int,
        error_code: str,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ):
        self.error_code = error_code
        self.message = message
        self.details = details or {}

        super().__init__(
            status_code=status_code,
            detail={
                "error_code": error_code,
                "message": message,
                "details": self.details
            }
        )


# ============================================================================
# Project-related anomalies
# ============================================================================

class ProjectNotFoundException(AivenirException):
    """Project not found"""

    def __init__(self, project_id: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.PROJECT_NOT_FOUND,
            message=f"Project not found",
            details={"project_id": project_id}
        )


class ProjectCreationFailedException(AivenirException):
    """Project creation failed"""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.PROJECT_CREATION_FAILED,
            message=f"Project creation failed: {reason}.",
            details={"reason": reason}
        )


class ProjectUpdateFailedException(AivenirException):
    """Project update failed"""

    def __init__(self, project_id: str, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.PROJECT_UPDATE_FAILED,
            message=f"Project update failed: {reason}",
            details={"project_id": project_id, "reason": reason}
        )


# ============================================================================
# End state related anomalies
# ============================================================================

class EndStateNotFoundException(AivenirException):
    """The final solution has not been found"""

    def __init__(self, end_state_id: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.END_STATE_NOT_FOUND,
            message=f"The final solution has not been found",
            details={"end_state_id": end_state_id}
        )


class EndStateGenerationFailedException(AivenirException):
    """Final generation failed"""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.END_STATE_GENERATION_FAILED,
            message=f"Final generation failed: {reason}",
            details={"reason": reason}
        )


# ============================================================================
# Node-related abnormalities
# ============================================================================

class NodeNotFoundException(AivenirException):
    """Node not found"""

    def __init__(self, node_id: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.NODE_NOT_FOUND,
            message=f"Node not found",
            details={"node_id": node_id}
        )


class NodeCreationFailedException(AivenirException):
    """Node creation failed"""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.NODE_CREATION_FAILED,
            message=f"Node creation failed: {reason}",
            details={"reason": reason}
        )


# ============================================================================
# Path-related anomalies
# ============================================================================

class PathNotFoundException(AivenirException):
    """Path not found"""

    def __init__(self, path_id: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error_code=ErrorCode.PATH_NOT_FOUND,
            message=f"Path not found",
            details={"path_id": path_id}
        )


class PathGenerationFailedException(AivenirException):
    """Path generation failed"""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.PATH_GENERATION_FAILED,
            message=f"Path generation failed: {reason}",
            details={"reason": reason}
        )


# ============================================================================
# LLM related abnormalities
# ============================================================================

class LLMTimeoutException(AivenirException):
    """LLM call timeout"""

    def __init__(self, timeout_seconds: float, attempt_count: int = 1):
        super().__init__(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            error_code=ErrorCode.LLM_TIMEOUT,
            message=f"LLM call timeout ({timeout_seconds} seconds, has been retried {attempt_count} multiple times).",
            details={
                "timeout_seconds": timeout_seconds,
                "attempt_count": attempt_count
            }
        )


class LLMRateLimitException(AivenirException):
    """LLM speed limit"""

    def __init__(self, retry_after: Optional[int] = None):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=ErrorCode.LLM_RATE_LIMIT,
            message=f"LLM API speed limit, please try again later.",
            details={"retry_after_seconds": retry_after} if retry_after else {}
        )


class LLMInvalidResponseException(AivenirException):
    """LLM response is invalid"""

    def __init__(self, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.LLM_INVALID_RESPONSE,
            message=f"LLM Response format is invalid: {reason}.",
            details={"reason": reason}
        )


class LLMAPIException(AivenirException):
    """LLM API Error"""

    def __init__(self, error_message: str):
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code=ErrorCode.LLM_API_ERROR,
            message=f"LLM API Call failed: {error_message}.",
            details={"error_message": error_message}
        )


# ============================================================================
# Database-related anomalies
# ============================================================================

class DatabaseException(AivenirException):
    """Database abnormality"""

    def __init__(self, operation: str, reason: str):
        super().__init__(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.DATABASE_ERROR,
            message=f"Database operation failed: {operation}.",
            details={"operation": operation, "reason": reason}
        )
