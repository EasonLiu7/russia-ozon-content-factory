from enum import StrEnum


class SourceIntakeMode(StrEnum):
    LINKS = "LINKS"
    ADAPTER = "ADAPTER"


class SourceIntakeTaskStatus(StrEnum):
    WAITING_EXECUTOR = "WAITING_EXECUTOR"
    COMPLETED = "COMPLETED"
    PARTIAL_FAILED = "PARTIAL_FAILED"
    FAILED = "FAILED"


class SourceIntakeItemStatus(StrEnum):
    WAITING_EXECUTOR = "WAITING_EXECUTOR"
    ACCEPTED = "ACCEPTED"
    REUSED = "REUSED"
    DUPLICATE = "DUPLICATE"
    FAILED = "FAILED"

