from enum import StrEnum


class FactScope(StrEnum):
    PRODUCT = "PRODUCT"
    SKU = "SKU"


class FactStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


class FactDecisionAction(StrEnum):
    CONFIRM = "CONFIRM"
    REJECT = "REJECT"
    SELECT = "SELECT"

