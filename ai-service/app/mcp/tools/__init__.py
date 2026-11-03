"""Pydantic contracts and asynchronous Week 2 stub handlers."""

from app.mcp.tools.check_warranty_policy import (
    CheckWarrantyPolicyInput,
    WarrantyPolicyChunk,
    check_warranty_policy,
)
from app.mcp.tools.create_support_ticket import (
    CreateSupportTicketInput,
    CreateTicketResult,
    create_support_ticket,
)
from app.mcp.tools.lookup_error_code import (
    ErrorCodeLookupResult,
    ErrorCodeSource,
    LookupErrorCodeInput,
    lookup_error_code,
)
from app.mcp.tools.search_user_manuals import (
    ManualSearchResult,
    SearchUserManualsInput,
    search_user_manuals,
)

__all__ = [
    "SearchUserManualsInput",
    "ManualSearchResult",
    "search_user_manuals",
    "LookupErrorCodeInput",
    "ErrorCodeSource",
    "ErrorCodeLookupResult",
    "lookup_error_code",
    "CheckWarrantyPolicyInput",
    "WarrantyPolicyChunk",
    "check_warranty_policy",
    "CreateSupportTicketInput",
    "CreateTicketResult",
    "create_support_ticket",
]
