# Entity Relationship Diagram (ERD) & Schema Specification

This document provides the database schema reference and Entity Relationship Diagram (ERD) for the Smart CS Assistant backend, generated from the 8 TypeORM entities in `backend/src/entities/`.

- **Schema DDL**: [schema.sql](./schema.sql)
- **Architecture & Technical Design Spec**: [2026-10-26-business-logic-tech-stack-design.md](../superpowers/specs/2026-10-26-business-logic-tech-stack-design.md) (see §3 Data Models)

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
    users {
        uuid id PK
        varchar email UK
        varchar password_hash
        users_role_enum role
        varchar full_name
        timestamp created_at
        timestamp updated_at
    }

    products {
        uuid id PK
        varchar model_code UK
        varchar name
        products_category_enum category
        text description
        varchar manufacturer
        timestamp created_at
        timestamp updated_at
    }

    knowledge_documents {
        uuid id PK
        uuid product_id FK "nullable"
        knowledge_documents_doc_type_enum doc_type
        varchar file_name
        varchar file_path
        knowledge_documents_status_enum status
        integer progress
        uuid uploaded_by FK
        text error_message
        timestamp created_at
        timestamp updated_at
    }

    document_chunks {
        uuid id PK
        uuid document_id FK
        text content
        vector embedding "vector(768) nullable"
        tsvector fts "Full-text search vector"
        jsonb metadata "default '{}'"
        timestamp created_at
    }

    chat_conversations {
        uuid id PK
        uuid user_id FK
        uuid product_id FK "nullable"
        varchar title "default 'Cuộc trò chuyện mới'"
        chat_conversations_status_enum status
        timestamp created_at
        timestamp updated_at
    }

    chat_messages {
        uuid id PK
        uuid conversation_id FK
        chat_messages_sender_enum sender
        text content
        jsonb citations "default '[]'"
        text safety_warning "nullable"
        jsonb suggested_action "nullable: { action, payload }"
        timestamp created_at
    }

    support_tickets {
        uuid id PK
        varchar ticket_code UK
        uuid conversation_id FK "nullable"
        uuid user_id FK
        uuid product_id FK "nullable"
        varchar product_model "nullable"
        varchar error_code "nullable"
        varchar subject
        text issue_description
        jsonb mcp_tool_logs
        support_tickets_status_enum status
        boolean created_by_ai
        timestamp created_at
        timestamp updated_at
    }

    ticket_messages {
        uuid id PK
        uuid ticket_id FK
        ticket_messages_sender_enum sender
        text content
        timestamp created_at
    }

    users ||--o{ knowledge_documents : "uploaded_by (RESTRICT)"
    products |o--o{ knowledge_documents : "product_id (SET NULL)"
    knowledge_documents ||--o{ document_chunks : "document_id (CASCADE)"
    users ||--o{ chat_conversations : "user_id (CASCADE)"
    products |o--o{ chat_conversations : "product_id (SET NULL)"
    chat_conversations ||--o{ chat_messages : "conversation_id (CASCADE)"
    chat_conversations |o--o{ support_tickets : "conversation_id (SET NULL)"
    users ||--o{ support_tickets : "user_id (CASCADE)"
    products |o--o{ support_tickets : "product_id (RESTRICT)"
    support_tickets ||--o{ ticket_messages : "ticket_id (CASCADE)"
```

---

## 2. Enumerated Types

Defined in `backend/src/entities/enums.ts`:

| Enum Name | Postgres Type | Allowed Values |
|---|---|---|
| `UserRole` | `users_role_enum` | `'admin'`, `'user'` |
| `ProductCategory` | `products_category_enum` | `'washing_machine'`, `'air_conditioner'`, `'fryer'`, `'network_device'` |
| `DocType` | `knowledge_documents_doc_type_enum` | `'manual'`, `'guide'`, `'faq'`, `'safety'`, `'catalog'`, `'dimensions'`, `'warranty_policy'`, `'other'` |
| `DocumentStatus` | `knowledge_documents_status_enum` | `'pending'`, `'processing'`, `'completed'`, `'failed'` |
| `ConversationStatus` | `chat_conversations_status_enum` | `'active'`, `'closed'` |
| `ChatSender` | `chat_messages_sender_enum` | `'user'`, `'assistant'` |
| `TicketStatus` | `support_tickets_status_enum` | `'open'`, `'in_progress'`, `'closed'` |
| `TicketSender` | `ticket_messages_sender_enum` | `'admin'`, `'user'` |

---

## 3. Foreign Key Delete Rules

Referential integrity rules verified from `information_schema.referential_constraints`:

| Table | Foreign Key Column | Referenced Table.Column | Delete Rule | Behavior |
|---|---|---|---|---|
| `knowledge_documents` | `product_id` | `products(id)` | `SET NULL` | Product deletion sets document `product_id` to `NULL`. |
| `knowledge_documents` | `uploaded_by` | `users(id)` | `RESTRICT` | User cannot be deleted if documents were uploaded by them. |
| `document_chunks` | `document_id` | `knowledge_documents(id)` | `CASCADE` | Deleting a document automatically deletes its chunks. |
| `chat_conversations` | `user_id` | `users(id)` | `CASCADE` | Deleting a user removes all their chat conversations. |
| `chat_conversations` | `product_id` | `products(id)` | `SET NULL` | Product deletion leaves conversation intact with `product_id = NULL`. |
| `chat_messages` | `conversation_id` | `chat_conversations(id)` | `CASCADE` | Deleting a conversation removes all associated chat messages. |
| `support_tickets` | `conversation_id` | `chat_conversations(id)` | `SET NULL` | Deleting an escalated conversation unlinks the ticket (`conversation_id = NULL`). |
| `support_tickets` | `user_id` | `users(id)` | `CASCADE` | Deleting a user removes their support tickets. |
| `support_tickets` | `product_id` | `products(id)` | `RESTRICT` | Product cannot be deleted if active support tickets reference it. |
| `ticket_messages` | `ticket_id` | `support_tickets(id)` | `CASCADE` | Deleting a ticket removes all ticket discussion messages. |

---

## 4. Implementation Notes for TV1 & TV4

- **Primary Keys**: All 8 tables use UUID primary keys (`id uuid DEFAULT uuid_generate_v4()`).
- **Vector Embeddings & Full-Text Search**:
  - `document_chunks.embedding` is `vector(768) NULL` (pgvector). Khi Backend nạp chunks thô ban đầu, `embedding` là `NULL` cho tới khi AI Service hoàn tất nhúng vector.
  - `document_chunks.fts` là `tsvector` kèm chỉ mục GIN, tự động sinh từ `content` để phục vụ tìm kiếm từ khóa và Hybrid Search RRF.
- **JSONB Defaults**:
  - `document_chunks.metadata` defaults to `'{}'::jsonb`.
  - `chat_messages.citations` defaults to `'[]'::jsonb`.
- **DocType Alignment**: Knowledge documents use `'manual'`, not `'user_manual'`.
- **Chat Senders**: Chat messages distinguish between `'user'` and `'assistant'`. Ticket messages distinguish between `'user'` and `'admin'`.
- **B-tree Indexes**: `chat_conversations.user_id`, `chat_messages.conversation_id`, `document_chunks.document_id`, `support_tickets.user_id`, `support_tickets.product_id`, `ticket_messages.ticket_id` (names auto-generated by TypeORM, see `schema.sql`).
- **Vector Indexing (ANN)**: No approximate nearest neighbor (ANN) index (such as `HNSW` or `IVFFlat`) is created yet; TV1 will choose the optimal indexing strategy during Phase 2 retrieval optimization.
