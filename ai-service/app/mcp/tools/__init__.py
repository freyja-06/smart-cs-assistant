"""Retrieval tools backed by indexed documentation."""

from app.mcp.tools.check_warranty_policy import (
    CheckWarrantyPolicyInput,
    WarrantyPolicyChunk,
    check_warranty_policy,
)
from app.mcp.tools.lookup_error_code import (
    ErrorCodeLookupResult,
    ErrorCodeSource,
    LookupErrorCodeInput,
    lookup_error_code,
)
from app.mcp.tools.search_knowledge_sources import (
    KnowledgeSourceCandidate,
    KnowledgeSourceSearchResult,
    SearchKnowledgeSourcesInput,
    search_knowledge_sources,
)
from app.mcp.tools.search_user_manuals import (
    ManualSearchResult,
    SearchUserManualsInput,
    search_user_manuals,
)

__all__ = [
    "SearchKnowledgeSourcesInput",
    "KnowledgeSourceCandidate",
    "KnowledgeSourceSearchResult",
    "search_knowledge_sources",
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
]
