-- Generated from TypeORM entities on branch feat/w1-tv2-8-entities-erd
-- Date: 2026-10-28
-- Do not edit by hand — regenerate

--
-- PostgreSQL database dump
--

\restrict KROoF3J8k4FLmtpCBL0OxK7cCuISDj4vlIJ84oP1lm4LJxjvTeLdfgdTWVaGZ73

-- Dumped from database version 16.15 (Debian 16.15-1.pgdg12+2)
-- Dumped by pg_dump version 16.15 (Debian 16.15-1.pgdg12+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: uuid-ossp; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS "uuid-ossp" WITH SCHEMA public;


--
-- Name: EXTENSION "uuid-ossp"; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION "uuid-ossp" IS 'generate universally unique identifiers (UUIDs)';


--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


--
-- Name: chat_conversations_status_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.chat_conversations_status_enum AS ENUM (
    'active',
    'closed'
);


--
-- Name: chat_messages_sender_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.chat_messages_sender_enum AS ENUM (
    'user',
    'assistant'
);


--
-- Name: knowledge_documents_doc_type_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.knowledge_documents_doc_type_enum AS ENUM (
    'manual',
    'guide',
    'faq',
    'safety',
    'catalog',
    'dimensions',
    'warranty_policy',
    'other'
);


--
-- Name: knowledge_documents_status_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.knowledge_documents_status_enum AS ENUM (
    'pending',
    'processing',
    'completed',
    'failed'
);


--
-- Name: products_category_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.products_category_enum AS ENUM (
    'washing_machine',
    'air_conditioner',
    'fryer',
    'network_device'
);


--
-- Name: support_tickets_status_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.support_tickets_status_enum AS ENUM (
    'open',
    'in_progress',
    'closed'
);


--
-- Name: ticket_messages_sender_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.ticket_messages_sender_enum AS ENUM (
    'admin',
    'user'
);


--
-- Name: users_role_enum; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.users_role_enum AS ENUM (
    'admin',
    'user'
);


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: chat_conversations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.chat_conversations (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    user_id uuid NOT NULL,
    product_id uuid,
    title character varying(255) DEFAULT 'Cuộc trò chuyện mới'::character varying NOT NULL,
    status public.chat_conversations_status_enum DEFAULT 'active'::public.chat_conversations_status_enum NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: chat_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.chat_messages (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    conversation_id uuid NOT NULL,
    sender public.chat_messages_sender_enum NOT NULL,
    content text NOT NULL,
    citations jsonb DEFAULT '[]'::jsonb NOT NULL,
    safety_warning text,
    suggested_action jsonb,
    mcp_tool_logs jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: ticket_confirmations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ticket_confirmations (
    confirmation_id uuid DEFAULT gen_random_uuid() NOT NULL,
    proposal_id uuid NOT NULL,
    user_id uuid NOT NULL,
    conversation_id uuid,
    payload jsonb NOT NULL,
    payload_hash character varying(64) NOT NULL,
    status character varying(32) DEFAULT 'pending'::character varying NOT NULL,
    ticket_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT uq_ticket_confirmations_proposal_id UNIQUE (proposal_id)
);


--
-- Name: document_chunks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_chunks (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    document_id uuid NOT NULL,
    content text NOT NULL,
    embedding public.vector(768),
    fts tsvector,
    metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: knowledge_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_documents (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    product_id uuid,
    doc_type public.knowledge_documents_doc_type_enum NOT NULL,
    file_name character varying NOT NULL,
    file_path character varying NOT NULL,
    status public.knowledge_documents_status_enum DEFAULT 'pending'::public.knowledge_documents_status_enum NOT NULL,
    progress integer DEFAULT 0 NOT NULL,
    uploaded_by uuid NOT NULL,
    error_message text,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: products; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.products (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    model_code character varying NOT NULL,
    name character varying NOT NULL,
    category public.products_category_enum NOT NULL,
    description text,
    manufacturer character varying,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: support_tickets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.support_tickets (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    ticket_code character varying(32) NOT NULL,
    conversation_id uuid,
    user_id uuid NOT NULL,
    product_id uuid,
    product_model character varying(100),
    error_code character varying,
    subject character varying(255) NOT NULL,
    issue_description text NOT NULL,
    mcp_tool_logs jsonb DEFAULT '[]'::jsonb NOT NULL,
    manual_idempotency_key character varying,
    manual_payload_hash character varying,
    status public.support_tickets_status_enum DEFAULT 'open'::public.support_tickets_status_enum NOT NULL,
    created_by_ai boolean DEFAULT false NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: UQ_support_tickets_owner_manual_key; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX "UQ_support_tickets_owner_manual_key" ON public.support_tickets USING btree (user_id, manual_idempotency_key);


--
-- Name: ticket_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ticket_messages (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    ticket_id uuid NOT NULL,
    sender public.ticket_messages_sender_enum NOT NULL,
    content text NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id uuid DEFAULT public.uuid_generate_v4() NOT NULL,
    email character varying NOT NULL,
    password_hash character varying NOT NULL,
    role public.users_role_enum DEFAULT 'user'::public.users_role_enum NOT NULL,
    full_name character varying NOT NULL,
    created_at timestamp without time zone DEFAULT now() NOT NULL,
    updated_at timestamp without time zone DEFAULT now() NOT NULL
);


--
-- Name: products PK_0806c755e0aca124e67c0cf6d7d; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.products
    ADD CONSTRAINT "PK_0806c755e0aca124e67c0cf6d7d" PRIMARY KEY (id);


--
-- Name: ticket_messages PK_37beb692dedf7eccb4e519ccec1; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ticket_messages
    ADD CONSTRAINT "PK_37beb692dedf7eccb4e519ccec1" PRIMARY KEY (id);


--
-- Name: knowledge_documents PK_402a3c43fb263aa5289670e4e21; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_documents
    ADD CONSTRAINT "PK_402a3c43fb263aa5289670e4e21" PRIMARY KEY (id);


--
-- Name: chat_messages PK_40c55ee0e571e268b0d3cd37d10; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_messages
    ADD CONSTRAINT "PK_40c55ee0e571e268b0d3cd37d10" PRIMARY KEY (id);


--
-- Name: document_chunks PK_7f9060084e9b872dbb567193978; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT "PK_7f9060084e9b872dbb567193978" PRIMARY KEY (id);


--
-- Name: support_tickets PK_942e8d8f5df86100471d2324643; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.support_tickets
    ADD CONSTRAINT "PK_942e8d8f5df86100471d2324643" PRIMARY KEY (id);


--
-- Name: users PK_a3ffb1c0c8416b9fc6f907b7433; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "PK_a3ffb1c0c8416b9fc6f907b7433" PRIMARY KEY (id);


--
-- Name: chat_conversations PK_ff117d9f57807c4f2e3034a39f3; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversations
    ADD CONSTRAINT "PK_ff117d9f57807c4f2e3034a39f3" PRIMARY KEY (id);


--
-- Name: users UQ_97672ac88f789774dd47f7c8be3; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT "UQ_97672ac88f789774dd47f7c8be3" UNIQUE (email);


--
-- Name: products UQ_f6d365282757a32c0d682e56fd2; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.products
    ADD CONSTRAINT "UQ_f6d365282757a32c0d682e56fd2" UNIQUE (model_code);


--
-- Name: support_tickets UQ_support_tickets_ticket_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.support_tickets
    ADD CONSTRAINT "UQ_support_tickets_ticket_code" UNIQUE (ticket_code);


--
-- Name: IDX_0002d3b065543ceb603d8aa983; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_0002d3b065543ceb603d8aa983" ON public.support_tickets USING btree (product_id);


--
-- Name: IDX_0b1eb4f1f984aab3c481c48468; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_0b1eb4f1f984aab3c481c48468" ON public.support_tickets USING btree (user_id);


--
-- Name: IDX_3d623662d4ee1219b23cf61e64; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_3d623662d4ee1219b23cf61e64" ON public.chat_messages USING btree (conversation_id);


--
-- Name: IDX_75b3a5f421dbf7b73778da519c; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_75b3a5f421dbf7b73778da519c" ON public.ticket_messages USING btree (ticket_id);


--
-- Name: IDX_7f9e5689ad3d7f45172fc156fb; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_7f9e5689ad3d7f45172fc156fb" ON public.chat_conversations USING btree (user_id);


--
-- Name: IDX_b371ff8bc1e4f65fc3d01420be; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX "IDX_b371ff8bc1e4f65fc3d01420be" ON public.document_chunks USING btree (document_id);

CREATE INDEX idx_document_chunks_fts ON public.document_chunks USING gin (fts);

CREATE INDEX idx_document_chunks_embedding_hnsw ON public.document_chunks USING hnsw (embedding public.vector_cosine_ops) WITH (m = 16, ef_construction = 64);

CREATE INDEX idx_document_chunks_pending_embed ON public.document_chunks USING btree (document_id) WHERE (embedding IS NULL);


--
-- Name: support_tickets FK_0002d3b065543ceb603d8aa983f; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.support_tickets
    ADD CONSTRAINT "FK_0002d3b065543ceb603d8aa983f" FOREIGN KEY (product_id) REFERENCES public.products(id) ON DELETE RESTRICT;


--
-- Name: knowledge_documents FK_05550ddf27c9bb24ac2c0905a8d; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_documents
    ADD CONSTRAINT "FK_05550ddf27c9bb24ac2c0905a8d" FOREIGN KEY (uploaded_by) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: support_tickets FK_0b1eb4f1f984aab3c481c48468a; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.support_tickets
    ADD CONSTRAINT "FK_0b1eb4f1f984aab3c481c48468a" FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: chat_conversations FK_20cf20ad60086ed1a9ecd9de470; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversations
    ADD CONSTRAINT "FK_20cf20ad60086ed1a9ecd9de470" FOREIGN KEY (product_id) REFERENCES public.products(id) ON DELETE SET NULL;


--
-- Name: chat_messages FK_3d623662d4ee1219b23cf61e649; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_messages
    ADD CONSTRAINT "FK_3d623662d4ee1219b23cf61e649" FOREIGN KEY (conversation_id) REFERENCES public.chat_conversations(id) ON DELETE CASCADE;


--
-- Name: ticket_messages FK_75b3a5f421dbf7b73778da519cb; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ticket_messages
    ADD CONSTRAINT "FK_75b3a5f421dbf7b73778da519cb" FOREIGN KEY (ticket_id) REFERENCES public.support_tickets(id) ON DELETE CASCADE;


--
-- Name: chat_conversations FK_7f9e5689ad3d7f45172fc156fbf; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.chat_conversations
    ADD CONSTRAINT "FK_7f9e5689ad3d7f45172fc156fbf" FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: knowledge_documents FK_9970620ad91ca19a3f648b92905; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_documents
    ADD CONSTRAINT "FK_9970620ad91ca19a3f648b92905" FOREIGN KEY (product_id) REFERENCES public.products(id) ON DELETE SET NULL;


--
-- Name: support_tickets FK_99e9de5235a1cc708fcbc218e49; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.support_tickets
    ADD CONSTRAINT "FK_99e9de5235a1cc708fcbc218e49" FOREIGN KEY (conversation_id) REFERENCES public.chat_conversations(id) ON DELETE SET NULL;


--
-- Name: document_chunks FK_b371ff8bc1e4f65fc3d01420be5; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_chunks
    ADD CONSTRAINT "FK_b371ff8bc1e4f65fc3d01420be5" FOREIGN KEY (document_id) REFERENCES public.knowledge_documents(id) ON DELETE CASCADE;


CREATE OR REPLACE FUNCTION public.document_chunks_fts_sync()
RETURNS trigger AS $$
BEGIN
    NEW.fts := to_tsvector('simple', coalesce(NEW.content, ''));
    RETURN NEW;
END
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_document_chunks_fts ON public.document_chunks;
CREATE TRIGGER trg_document_chunks_fts
BEFORE INSERT OR UPDATE OF content
ON public.document_chunks
FOR EACH ROW
EXECUTE FUNCTION public.document_chunks_fts_sync();


--
-- PostgreSQL database dump complete
--

\unrestrict KROoF3J8k4FLmtpCBL0OxK7cCuISDj4vlIJ84oP1lm4LJxjvTeLdfgdTWVaGZ73

