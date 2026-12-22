"""Domain enum constants aligned with PostgreSQL CHECK constraints."""

DIET_VALUES = ("veg", "jain", "eggetarian", "nonveg")
VEG_TYPE_VALUES = ("veg", "egg", "nonveg")
CART_STATUS_VALUES = ("ACTIVE", "CONVERTED", "CLEARED")
CONFIRMATION_STATUS_VALUES = ("PENDING", "CONSUMED", "INVALIDATED", "EXPIRED")
FIRST_APPROVAL_STATUS_VALUES = ("PENDING", "APPROVED", "REJECTED")
SECOND_APPROVAL_STATUS_VALUES = ("NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED")
ORDER_STATUS_VALUES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
)
CHAT_ROLE_VALUES = ("user", "assistant", "tool")
AUDIT_OUTCOME_VALUES = ("ALLOW", "DENY", "INFO")


def sql_in_list(values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"({quoted})"
