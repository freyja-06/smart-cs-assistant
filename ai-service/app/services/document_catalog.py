import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import httpx
from app.config import Settings
from app.core.service_auth import valid_service_secret
from app.schemas.catalog import DocumentCatalogEntry, DocumentCatalogSnapshot

logger = logging.getLogger(__name__)

CatalogCacheState = Literal["unavailable", "empty", "fresh", "stale"]
CatalogUpdateStatus = Literal["applied", "already_applied"]


@dataclass(frozen=True)
class CatalogCacheUpdate:
    status: CatalogUpdateStatus
    version: str


class CatalogSnapshotStaleError(ValueError):
    pass


class CatalogSnapshotCollisionError(ValueError):
    pass


class CatalogSnapshotUnavailableError(RuntimeError):
    pass


_WARRANTY_STEM_PREFIX_RE = re.compile(
    r"^(?:warranty[_\s-]*policy[_\s-]*|chinh[_\s-]*sach[_\s-]*bao[_\s-]*hanh[_\s-]*|"
    r"bao[_\s-]*hanh[_\s-]*|policy[_\s-]*)",
    re.IGNORECASE,
)
_WARRANTY_STEM_SUFFIX_RE = re.compile(
    r"(?:[_\s-]*warranty(?:[_\s-]*policy)?|[_\s-]*bao[_\s-]*hanh|[_\s-]*policy)$",
    re.IGNORECASE,
)
_GENERIC_WARRANTY_STEMS = frozenset(
    {"warranty", "policy", "manual", "general", "document", "tai lieu"}
)


def _format_inferred_brand(stem: str) -> str | None:
    """Derive a canonical-looking brand from a warranty filename stem."""
    cleaned = _WARRANTY_STEM_PREFIX_RE.sub("", stem.strip())
    cleaned = _WARRANTY_STEM_SUFFIX_RE.sub("", cleaned).strip(" _-.")
    cleaned = re.sub(r"[_\s]+", " ", cleaned).strip()
    if not cleaned or len(cleaned) < 2 or len(cleaned) > 32:
        return None
    if cleaned.isdigit() or cleaned.casefold() in _GENERIC_WARRANTY_STEMS:
        return None
    if "-" in cleaned:
        parts = [part for part in cleaned.split("-") if part]
        formatted = "-".join(
            (
                part.upper()
                if len(part) <= 2
                else (part if any(ch.islower() for ch in part) else part.capitalize())
            )
            for part in parts
        )
        return formatted or None
    if cleaned.isupper() and len(cleaned) > 3:
        return cleaned.capitalize()
    return cleaned


def infer_entry_brand(entry: DocumentCatalogEntry) -> str | None:
    """Return explicit brand/manufacturer or derive it from a warranty filename."""
    explicit = (entry.brand or entry.manufacturer or "").strip()
    if explicit:
        return explicit
    if entry.doc_type == "warranty_policy" and entry.file_name:
        stem = Path(entry.file_name).stem
        return _format_inferred_brand(stem)
    return None


_PREFIX_SLASH_MODEL_RE = re.compile(
    r"^([A-Za-z]{2,4})/([A-Za-z]{2,4})(-[A-Za-z0-9-]+)$"
)
_SUFFIX_SLASH_MODEL_RE = re.compile(
    r"^([A-Za-z]{1,5}\d{2,}[A-Za-z0-9-]*)/([A-Za-z0-9]{1,4})$"
)
_UNIT_OR_SPEC_TOKEN_RE = re.compile(
    r"^(?:\d+[a-z]{1,4}|(?:wifi|usb|hdmi|wpa|ipv|gen|ver|rev|page|trang)\d+[a-z]?)$",
    re.IGNORECASE,
)
_HYPHENATED_MODEL_ALIAS_RE = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{1,4}-[A-Za-z0-9]*\d[A-Za-z0-9]*(?:-[A-Za-z0-9]{1,4})?)(?![A-Za-z0-9])"
)


def _is_model_alias_token(token: str) -> bool:
    cleaned = token.strip()
    if len(cleaned) < 4:
        return False
    has_alpha = any(ch.isalpha() for ch in cleaned)
    has_digit = any(ch.isdigit() for ch in cleaned)
    if not (has_alpha and has_digit):
        return False
    if _UNIT_OR_SPEC_TOKEN_RE.fullmatch(cleaned):
        return False
    return True


def extract_metadata_model_aliases(text: str | None) -> list[str]:
    """Extract distinctive model/series tokens from product name or file name."""
    if not text or not text.strip():
        return []
    aliases: list[str] = []
    for match in _HYPHENATED_MODEL_ALIAS_RE.finditer(text):
        token = match.group(1)
        if _is_model_alias_token(token):
            aliases.append(token.casefold())
    for chunk in re.split(r"[^A-Za-z0-9]+", text):
        if _is_model_alias_token(chunk):
            aliases.append(chunk.casefold())
    return list(dict.fromkeys(aliases))


def extract_model_subcodes(model_code: str) -> list[str]:
    """Extract lowercased sub-codes and numeric suffix aliases from model codes."""
    cleaned = model_code.strip()
    if not cleaned:
        return []

    subcodes: list[str] = []
    prefix_match = _PREFIX_SLASH_MODEL_RE.match(cleaned)
    if prefix_match:
        p1, p2, body = prefix_match.groups()
        subcodes.append(f"{p2}{body}".casefold())
        subcodes.append(f"{p1}{body}".casefold())
    else:
        suffix_match = _SUFFIX_SLASH_MODEL_RE.match(cleaned)
        if suffix_match:
            subcodes.append(suffix_match.group(1).casefold())

    for chunk in re.split(r"[^A-Za-z0-9]+", cleaned):
        if len(chunk) >= 4 and any(char.isdigit() for char in chunk):
            subcodes.append(chunk.casefold())
    return list(dict.fromkeys(subcodes))


@dataclass(frozen=True)
class CatalogMemoryIndex:
    """Immutable RAM lookup index rebuilt atomically on catalog snapshot updates."""

    version: str | None = None
    brands_set: frozenset[str] = field(default_factory=frozenset)
    brands_casefold_map: dict[str, str] = field(default_factory=dict)
    models_set: frozenset[str] = field(default_factory=frozenset)
    models_casefold_map: dict[str, str] = field(default_factory=dict)
    model_subcodes_map: dict[str, tuple[str, ...]] = field(default_factory=dict)
    product_names_map: dict[str, tuple[str, ...]] = field(default_factory=dict)
    entries_by_brand: dict[str, tuple[DocumentCatalogEntry, ...]] = field(
        default_factory=dict
    )
    entries_by_model: dict[str, tuple[DocumentCatalogEntry, ...]] = field(
        default_factory=dict
    )
    entries_by_id: dict[str, DocumentCatalogEntry] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> "CatalogMemoryIndex":
        return cls()

    @classmethod
    def from_snapshot(
        cls, snapshot: DocumentCatalogSnapshot | None
    ) -> "CatalogMemoryIndex":
        if snapshot is None:
            return cls.empty()

        brands_casefold: dict[str, str] = {}
        models_casefold: dict[str, str] = {}
        subcodes_bucket: dict[str, list[str]] = {}
        product_names_bucket: dict[str, list[str]] = {}
        by_brand: dict[str, list[DocumentCatalogEntry]] = {}
        by_model: dict[str, list[DocumentCatalogEntry]] = {}
        by_id: dict[str, DocumentCatalogEntry] = {}

        for entry in snapshot.entries:
            by_id[entry.document_id] = entry

            brand = (infer_entry_brand(entry) or "").strip()
            if brand:
                brand_key = brand.casefold()
                canonical_brand = brands_casefold.setdefault(brand_key, brand)
                by_brand.setdefault(canonical_brand.casefold(), []).append(entry)

            model = (entry.product_model or "").strip()
            if model:
                model_key = model.casefold()
                canonical_model = models_casefold.setdefault(model_key, model)
                by_model.setdefault(canonical_model.casefold(), []).append(entry)
                subcodes = [
                    *extract_model_subcodes(canonical_model),
                    *extract_metadata_model_aliases(entry.product_name),
                    *extract_metadata_model_aliases(entry.normalized_file_name),
                ]
                for sub in dict.fromkeys(subcodes):
                    if sub == model_key:
                        continue
                    bucket = subcodes_bucket.setdefault(sub, [])
                    if canonical_model not in bucket:
                        bucket.append(canonical_model)
                product_name = (entry.product_name or "").strip()
                if product_name and product_name.casefold() != model_key:
                    name_bucket = product_names_bucket.setdefault(
                        product_name.casefold(), []
                    )
                    if canonical_model not in name_bucket:
                        name_bucket.append(canonical_model)

        return cls(
            version=snapshot.version,
            brands_set=frozenset(brands_casefold.values()),
            brands_casefold_map=brands_casefold,
            models_set=frozenset(models_casefold.values()),
            models_casefold_map=models_casefold,
            model_subcodes_map={k: tuple(v) for k, v in subcodes_bucket.items()},
            product_names_map={k: tuple(v) for k, v in product_names_bucket.items()},
            entries_by_brand={k: tuple(v) for k, v in by_brand.items()},
            entries_by_model={k: tuple(v) for k, v in by_model.items()},
            entries_by_id=by_id,
        )


class DocumentCatalogCache:
    def __init__(self, freshness_ttl_seconds: float = 3600):
        self._snapshot: DocumentCatalogSnapshot | None = None
        self._index: CatalogMemoryIndex = CatalogMemoryIndex.empty()
        self._lock = asyncio.Lock()
        self._freshness_ttl = timedelta(seconds=freshness_ttl_seconds)

    async def accept(self, snapshot: DocumentCatalogSnapshot) -> CatalogCacheUpdate:
        async with self._lock:
            if self._snapshot is None:
                self._snapshot = snapshot.model_copy(deep=True)
                self._index = CatalogMemoryIndex.from_snapshot(self._snapshot)
                return CatalogCacheUpdate("applied", snapshot.version)

            current = self._snapshot
            current_order = self._version_order(current.version)
            incoming_order = self._version_order(snapshot.version)
            if incoming_order < current_order:
                raise CatalogSnapshotStaleError(
                    f"Catalog version {snapshot.version} is older than {current.version}"
                )
            if incoming_order == current_order:
                if self._canonical(current) == self._canonical(snapshot):
                    return CatalogCacheUpdate("already_applied", snapshot.version)
                raise CatalogSnapshotCollisionError(
                    f"Catalog version {snapshot.version} has different content"
                )

            self._snapshot = snapshot.model_copy(deep=True)
            self._index = CatalogMemoryIndex.from_snapshot(self._snapshot)
            return CatalogCacheUpdate("applied", snapshot.version)

    def get_memory_index(self) -> CatalogMemoryIndex:
        """Return the latest immutable RAM lookup index."""
        return self._index

    async def synchronize_from_backend(self, settings: Settings) -> bool:
        base_url = settings.backend_internal_url.rstrip("/")
        secret = settings.ticket_dispatch_secret.get_secret_value()
        if not base_url or not valid_service_secret(secret):
            logger.warning("Document catalog startup sync is not configured")
            return False

        url = f"{base_url}/api/v1/internal/document-catalog"
        for attempt in range(3):
            try:
                async with httpx.AsyncClient(
                    timeout=5.0, follow_redirects=False
                ) as client:
                    response = await client.get(
                        url,
                        headers={"Authorization": f"Bearer {secret}"},
                    )
                if response.status_code == 200:
                    snapshot = DocumentCatalogSnapshot.model_validate(response.json())
                    await self.accept(snapshot)
                    return True
                if response.status_code in {401, 403, 404, 422}:
                    logger.warning(
                        "Document catalog startup sync rejected",
                        extra={"status": response.status_code},
                    )
                    return False
            except (httpx.HTTPError, ValueError, CatalogSnapshotStaleError):
                pass
            if attempt < 2:
                await asyncio.sleep(0.2 * (2**attempt))
        logger.warning("Document catalog startup sync failed after bounded retries")
        return False

    async def get_catalog(self) -> DocumentCatalogSnapshot | None:
        async with self._lock:
            return self._snapshot.model_copy(deep=True) if self._snapshot else None

    async def get_catalog_state(self) -> CatalogCacheState:
        return await self.get_state()

    async def get_catalog_version(self) -> str | None:
        return await self.get_version()

    async def get_state(self) -> CatalogCacheState:
        async with self._lock:
            if self._snapshot is None:
                return "unavailable"
            if self._is_stale(self._snapshot):
                return "stale"
            if not self._snapshot.entries:
                return "empty"
            return "fresh"

    async def get_version(self) -> str | None:
        async with self._lock:
            return self._snapshot.version if self._snapshot else None

    async def get_full_context(self) -> str:
        async with self._lock:
            snapshot = self._snapshot
            if snapshot is None:
                return (
                    "<document_catalog_context>\n"
                    "Catalog state: unavailable. No valid catalog snapshot has been synchronized.\n"
                    "Do not claim that the knowledge corpus is empty.\n"
                    "</document_catalog_context>"
                )

            state = (
                "stale"
                if self._is_stale(snapshot)
                else ("empty" if not snapshot.entries else "fresh")
            )
            lines = [
                "<document_catalog_context>",
                "This is the complete metadata catalog for all synchronized documents.",
                f"Catalog state: {state}",
                f"Catalog version: {snapshot.version}",
                f"Generated at: {snapshot.generated_at.isoformat()}",
                f"Total documents: {snapshot.total_documents}",
                f"Retrieval-ready documents: {snapshot.retrieval_ready_count}",
                "This is metadata only: it is not technical or policy evidence and is never a citation.",
                "Use it to identify the likely source, then call the appropriate MCP evidence tool.",
            ]
            for index, entry in enumerate(snapshot.entries, start=1):
                lines.extend(
                    [
                        f"{index}. Document ID: {entry.document_id}",
                        f"   Filename: {entry.file_name}",
                        f"   Normalized filename: {entry.normalized_file_name}",
                        f"   Type: {entry.doc_type}",
                        f"   Manufacturer: {entry.manufacturer or 'Not specified'}",
                        f"   Brand: {entry.brand or 'Not specified'}",
                        f"   Model: {entry.product_model or 'Not specified'}",
                        f"   Category: {entry.category or 'Not specified'}",
                        f"   Sections: {', '.join(entry.section_titles) or 'Not specified'}",
                        f"   Total chunks: {entry.total_chunks}",
                        f"   Indexed chunks: {entry.indexed_chunks}",
                        f"   Status: {entry.status}",
                        f"   Retrieval ready: {str(entry.retrieval_ready).lower()}",
                    ]
                )
            lines.append("</document_catalog_context>")
            return "\n".join(lines)

    async def get_compact_context(
        self,
        *,
        query: str | None = None,
        max_entries: int = 50,
        max_chars: int = 12_000,
    ) -> str:
        async with self._lock:
            snapshot = self._snapshot
            if snapshot is None:
                return (
                    "<document_catalog_context>\n"
                    "Catalog state: unavailable. No valid catalog snapshot has been synchronized.\n"
                    "Do not claim that the knowledge corpus is empty.\n"
                    "</document_catalog_context>"
                )

            state = (
                "stale"
                if self._is_stale(snapshot)
                else ("empty" if not snapshot.entries else "fresh")
            )
            lines = [
                "<document_catalog_context>",
                f"Catalog state: {state}",
                f"Catalog version: {snapshot.version}",
                f"Generated at: {snapshot.generated_at.isoformat()}",
                f"Total documents: {snapshot.total_documents}",
                f"Retrieval-ready documents: {snapshot.retrieval_ready_count}",
                "This is metadata only, not technical or policy evidence, and not a citation.",
                "Use MCP evidence retrieval before answering technical or policy questions.",
            ]
            selected = self._select_entries(snapshot.entries, query, max_entries)
            if len(selected) < len(snapshot.entries):
                lines.append(
                    f"Showing {len(selected)} metadata entries; the complete corpus is available in the in-memory document catalog."
                )

            closing = "</document_catalog_context>"
            rendered = list(lines)
            for index, entry in enumerate(selected, start=1):
                entry_lines = [
                    f"{index}. {entry.file_name}",
                    f"   Document ID: {entry.document_id}",
                    f"   Brand: {entry.brand or 'Not specified'}",
                    f"   Model: {entry.product_model or 'Not specified'}",
                    f"   Category: {entry.category or 'Not specified'}",
                    f"   Type: {entry.doc_type}",
                    f"   Sections: {', '.join(entry.section_titles) or 'Not specified'}",
                    f"   Retrieval ready: {str(entry.retrieval_ready).lower()}",
                ]
                candidate = "\n".join(rendered + entry_lines + [closing])
                if len(candidate) > max_chars:
                    break
                rendered.extend(entry_lines)

            result = "\n".join(rendered + [closing])
            if len(result) > max_chars:
                result = result[: max(0, max_chars - len(closing))] + closing
            return result

    @staticmethod
    def _version_order(version: str) -> int:
        return int(version.removeprefix("txid:"))

    @staticmethod
    def _canonical(snapshot: DocumentCatalogSnapshot) -> str:
        return json.dumps(
            snapshot.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
        )

    def _is_stale(self, snapshot: DocumentCatalogSnapshot) -> bool:
        generated_at = snapshot.generated_at
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - generated_at > self._freshness_ttl

    @staticmethod
    def _select_entries(
        entries: list[DocumentCatalogEntry], query: str | None, max_entries: int
    ) -> list[DocumentCatalogEntry]:
        if not query:
            return entries[:max_entries]
        needle = query.casefold()
        matching = [
            entry
            for entry in entries
            if needle in entry.file_name.casefold()
            or needle in (entry.brand or "").casefold()
            or needle in (entry.product_name or "").casefold()
            or needle in (entry.product_model or "").casefold()
            or needle in (entry.category or "").casefold()
            or any(needle in section.casefold() for section in entry.section_titles)
        ]
        return (matching or entries)[:max_entries]
