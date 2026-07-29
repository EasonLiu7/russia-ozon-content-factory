from enum import StrEnum


class SubscriptionStatus(StrEnum):
    TRIAL = "trial"
    ACTIVE = "active"
    RENEWAL_DUE = "renewal_due"
    GRACE_PERIOD = "grace_period"
    READ_ONLY = "read_only"
    TERMINATED = "terminated"


class AiLedgerEntryKind(StrEnum):
    RESERVE = "reserve"
    SETTLE = "settle"
    RELEASE = "release"
    ADJUSTMENT = "adjustment"


class StorageCategory(StrEnum):
    ORIGINAL = "original"
    GENERATED = "generated"
    FROZEN = "frozen"
    EXPORT = "export"
