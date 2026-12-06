"""PostgreSQL/pgvector Phase 2 E2E test with isolated committed fixtures."""

import json
import os
import uuid
from datetime import datetime, timezone

import pytest
from app.config import get_settings
from app.core.database import AsyncSessionLocal, engine
from app.core.hybrid_search import execute_hybrid_rrf_search
from app.schemas.catalog import (
    CatalogOperationalCounts,
    DocumentCatalogEntry,
    DocumentCatalogSnapshot,
)
from app.services.catalog.source_selector import select_catalog_sources
from app.services.document_catalog import DocumentCatalogCache
from app.services.embedding import DeterministicLocalEmbeddingService
from app.services.entity_resolution.entity_resolver import resolve_entities
from app.services.orchestration.decision_engine import decide_strategy
from app.services.orchestration.state import (
    ConfidenceBreakdown,
    EntityResolutionItem,
    IntentType,
    QueryState,
    QuerySubTask,
    RetrievalRequest,
)
from app.services.query_engine.conversation_resolver import resolve_conversation_context
from app.services.query_engine.entity_extractor import extract_entities
from app.services.query_engine.input_processor import process_input
from app.services.query_engine.intent_classifier import classify_intent
from app.services.retrieval.retriever import execute_retrieval_requests
from sqlalchemy import text


@pytest.mark.anyio
async def test_phase2_postgres_pipeline_real_fixture():
    settings = get_settings()
    require = os.getenv("REQUIRE_POSTGRES_INTEGRATION") == "1"
    try:
        async with engine.connect() as conn:
            tables = await conn.execute(
                text("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='public' AND table_name IN
                    ('users','products','knowledge_documents','document_chunks')""")
            )
            found = {row[0] for row in tables}
        missing = {
            "users",
            "products",
            "knowledge_documents",
            "document_chunks",
        } - found
        if missing:
            message = f"missing PostgreSQL tables: {sorted(missing)}"
            if require:
                pytest.fail(message)
            pytest.skip(message)
    except Exception as exc:
        if require:
            pytest.fail(f"PostgreSQL integration unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration unavailable: {exc}")

    suffix = uuid.uuid4().hex[:10]
    user_id = uuid.uuid4()
    pan_model = f"CU/CS-XU9BKH-8-{suffix}"
    philips_model = f"HD9252/90-{suffix}"
    product_ids = [uuid.uuid4(), uuid.uuid4()]
    document_ids = [uuid.uuid4() for _ in range(4)]
    chunk_ids = [uuid.uuid4() for _ in range(4)]
    settings_obj = settings
    embedding = DeterministicLocalEmbeddingService(settings_obj)
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""INSERT INTO users (id,email,password_hash,role,full_name)
                    VALUES (:id,:email,:password,'user',:name)"""),
                {
                    "id": user_id,
                    "email": f"phase2-{suffix}@example.test",
                    "password": "x",
                    "name": "Phase2 Test",
                },
            )
            await session.execute(
                text("""INSERT INTO products (id,model_code,name,category,manufacturer)
                    VALUES (:id,:model,:name,'air_conditioner',:brand),
                           (:id2,:model2,:name2,'fryer',:brand2)"""),
                {
                    "id": product_ids[0],
                    "model": pan_model,
                    "name": pan_model,
                    "brand": "Panasonic",
                    "id2": product_ids[1],
                    "model2": philips_model,
                    "name2": philips_model,
                    "brand2": "Philips",
                },
            )
            statuses = ["completed", "processing", "failed", "completed"]
            product_for_doc = [
                product_ids[0],
                product_ids[0],
                product_ids[0],
                product_ids[1],
            ]
            for doc_id, status, product_id in zip(
                document_ids, statuses, product_for_doc
            ):
                await session.execute(
                    text(
                        """INSERT INTO knowledge_documents
                        (id,product_id,doc_type,file_name,file_path,status,progress,uploaded_by)
                        VALUES (:id,:product,'manual',:file,:path,:status,:progress,:user)"""
                    ),
                    {
                        "id": doc_id,
                        "product": product_id,
                        "file": f"phase2-{doc_id}.pdf",
                        "path": f"/tmp/phase2-{doc_id}.pdf",
                        "status": status,
                        "progress": 100 if status == "completed" else 0,
                        "user": user_id,
                    },
                )
            contents = [
                "Panasonic H11 completed guidance",
                "Panasonic H11 processing decoy",
                "Panasonic H11 failed decoy",
                "Philips H11 cross brand decoy",
            ]
            vectors = (await embedding.embed(contents))["embedding"]
            for chunk_id, doc_id, content, vector in zip(
                chunk_ids, document_ids, contents, vectors
            ):
                await session.execute(
                    text(
                        """INSERT INTO document_chunks
                        (id,document_id,chunk_index,content,embedding,metadata)
                        VALUES (:id,:doc,0,:content,CAST(:embedding AS vector),CAST(:metadata AS jsonb))"""
                    ),
                    {
                        "id": chunk_id,
                        "doc": doc_id,
                        "content": content,
                        "embedding": "[" + ",".join(map(str, vector)) + "]",
                        "metadata": '{"doc_type":"manual","product_model":"'
                        + (pan_model if doc_id != document_ids[3] else philips_model)
                        + '","section_title":"H11"}',
                    },
                )
            await session.commit()

        query = f"Điều hòa Panasonic {pan_model} báo lỗi H11"
        state = QueryState(
            trace_id=f"phase2-{suffix}", tenant_scope="default", raw_query=query
        )
        state = state.model_copy(
            update=process_input(
                state, max_chars=settings_obj.pipeline_tuning.max_query_chars
            )
        )
        entities = extract_entities(state.raw_query, state.normalized_query)
        intent = classify_intent(state.normalized_query, entities)
        state = state.model_copy(
            update={
                "intent": intent.intent,
                "secondary_intents": intent.secondary_intents,
                "extracted_brands": entities.brands,
                "extracted_models": entities.models,
                "extracted_error_codes": entities.error_codes,
                "extracted_doc_types": entities.doc_types,
                "confidence": ConfidenceBreakdown(intent_confidence=intent.confidence),
            }
        )
        state = state.model_copy(
            update=resolve_conversation_context(state, history_window=6).model_dump(
                exclude_unset=True, exclude_none=True
            )
        )
        state = state.model_copy(
            update=resolve_entities(
                state,
                await _catalog(document_ids, pan_model, philips_model),
                settings_obj.pipeline_tuning,
            )
        )
        assert decide_strategy(state).requires_retrieval

        cache = await _catalog(document_ids, pan_model, philips_model)
        selected = select_catalog_sources(
            QuerySubTask(
                sub_query_id="q1",
                query=query,
                intent=IntentType.ERROR_CODE_LOOKUP,
                brand="Panasonic",
                product_model=pan_model,
                error_code="H11",
            ),
            cache,
            tuning=settings_obj.pipeline_tuning,
        )
        assert selected.selected_document_ids == [str(document_ids[0])]
        request = RetrievalRequest(
            sub_query_id="q1",
            query=query,
            brand="Panasonic",
            product_model=pan_model,
            error_code="H11",
            document_ids=selected.selected_document_ids,
            top_k=5,
        )
        outcome = await execute_retrieval_requests(
            [request], embedding_service=embedding, tuning=settings_obj.pipeline_tuning
        )
        rows = outcome.results["q1"]
        assert not outcome.errors, outcome.errors
        assert len(rows) == 1
        assert rows[0]["chunk_id"] == str(chunk_ids[0])
        assert rows[0]["source_status"] == "completed"
        assert state.tenant_scope == "default"
        denied = select_catalog_sources(
            QuerySubTask(
                sub_query_id="q2",
                query=query,
                intent=IntentType.ERROR_CODE_LOOKUP,
                brand="Panasonic",
                product_model=pan_model,
            ),
            cache,
            tenant_scope="unauthorized",
            tuning=settings_obj.pipeline_tuning,
        )
        assert denied.selected_document_ids == []
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("DELETE FROM document_chunks WHERE id = ANY(:ids)"),
                {"ids": chunk_ids},
            )
            await session.execute(
                text("DELETE FROM knowledge_documents WHERE id = ANY(:ids)"),
                {"ids": document_ids},
            )
            await session.execute(
                text("DELETE FROM products WHERE id = ANY(:ids)"), {"ids": product_ids}
            )
            await session.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": user_id}
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.anyio
async def test_phase2_postgres_multidoctype_pipeline_real_fixture():
    """Verify Layer 5-6 retrieval across completed non-manual document types."""
    settings = get_settings()
    require = os.getenv("REQUIRE_POSTGRES_INTEGRATION") == "1"
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='public' AND table_name IN
                    ('users','products','knowledge_documents','document_chunks')""")
            )
            missing = {
                "users",
                "products",
                "knowledge_documents",
                "document_chunks",
            } - {row[0] for row in result}
        if missing:
            message = f"missing PostgreSQL tables: {sorted(missing)}"
            if require:
                pytest.fail(message)
            pytest.skip(message)
    except Exception as exc:
        if require:
            pytest.fail(f"PostgreSQL integration unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration unavailable: {exc}")

    suffix = uuid.uuid4().hex[:10]
    user_id = uuid.uuid4()
    product_id = uuid.uuid4()
    pan_model = f"CS-XU9BKH-9-{suffix}"
    document_ids = [uuid.uuid4() for _ in range(4)]
    chunk_ids = [uuid.uuid4() for _ in range(4)]
    doc_types = ["dimensions", "safety", "faq", "warranty_policy"]
    contents = [
        "Kích thước 799 x 295 x 209 mm, trọng lượng 9 kg.",
        "Cảnh báo an toàn: ngắt aptomat trước khi vệ sinh.",
        "Câu hỏi thường gặp: tiếng ồn khi mới bật máy.",
        "Chính sách bảo hành Panasonic: thời hạn bảo hành 12 tháng.",
    ]
    embedding = DeterministicLocalEmbeddingService(settings)
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""INSERT INTO users (id,email,password_hash,role,full_name)
                    VALUES (:id,:email,'x','user','Phase2 Multi Doc')"""),
                {"id": user_id, "email": f"multi-{suffix}@example.test"},
            )
            await session.execute(
                text("""INSERT INTO products
                    (id,model_code,name,category,manufacturer)
                    VALUES (:id,:model,:model,'air_conditioner','Panasonic')"""),
                {"id": product_id, "model": pan_model},
            )
            for doc_id, doc_type in zip(document_ids, doc_types):
                await session.execute(
                    text("""INSERT INTO knowledge_documents
                        (id,product_id,doc_type,file_name,file_path,status,progress,uploaded_by)
                        VALUES (:id,:product,CAST(:doc_type AS knowledge_documents_doc_type_enum),
                        :file,:path,'completed',100,:user)"""),
                    {
                        "id": doc_id,
                        "product": (
                            None if doc_type == "warranty_policy" else product_id
                        ),
                        "doc_type": doc_type,
                        "file": f"multi-Panasonic-{doc_type}-{suffix}.pdf",
                        "path": f"/tmp/multi-{doc_type}-{suffix}.pdf",
                        "user": user_id,
                    },
                )
            vectors = (await embedding.embed(contents))["embedding"]
            for chunk_id, doc_id, doc_type, content, vector in zip(
                chunk_ids, document_ids, doc_types, contents, vectors
            ):
                metadata = (
                    '{"doc_type":"%s","brand":"Panasonic","product_model":"%s"}'
                    % (doc_type, pan_model)
                )
                await session.execute(
                    text(
                        """INSERT INTO document_chunks
                        (id,document_id,chunk_index,content,embedding,metadata)
                        VALUES (:id,:doc,0,:content,CAST(:embedding AS vector),CAST(:metadata AS jsonb))"""
                    ),
                    {
                        "id": chunk_id,
                        "doc": doc_id,
                        "content": content,
                        "embedding": "[" + ",".join(map(str, vector)) + "]",
                        "metadata": metadata,
                    },
                )
            await session.commit()

        cache = await _multidoctype_catalog(document_ids, pan_model, doc_types)
        cases = [
            (
                "dimensions",
                IntentType.SPECIFICATION,
                "Kích thước 799 x 295 x 209 mm, trọng lượng 9 kg.",
                ["dimensions"],
                True,
            ),
            (
                "warranty",
                IntentType.WARRANTY,
                "Chính sách bảo hành Panasonic: thời hạn bảo hành 12 tháng.",
                [],
                False,
            ),
            (
                "safety",
                IntentType.TROUBLESHOOTING,
                "Cảnh báo an toàn: ngắt aptomat trước khi vệ sinh.",
                ["safety"],
                True,
            ),
        ]
        for key, intent, query, explicit_types, model_scoped in cases:
            state = QueryState(
                trace_id=f"multi-{suffix}-{key}",
                tenant_scope="default",
                raw_query=query,
                normalized_query=query,
                intent=intent,
                resolved_entities=[
                    EntityResolutionItem(
                        entity_type="brand",
                        original_value="Panasonic",
                        canonical_value="Panasonic",
                        match_type="exact",
                        confidence=1.0,
                        is_confirmed=True,
                    ),
                    EntityResolutionItem(
                        entity_type="product_model",
                        original_value=pan_model,
                        canonical_value=pan_model,
                        match_type="exact",
                        confidence=1.0,
                        is_confirmed=True,
                    ),
                ],
            )
            assert decide_strategy(state).requires_retrieval
            selected = select_catalog_sources(
                QuerySubTask(
                    sub_query_id=key,
                    query=query,
                    intent=intent,
                    brand="Panasonic",
                    product_model=pan_model,
                    document_types=explicit_types,
                ),
                cache,
                tuning=settings.pipeline_tuning,
            )
            assert selected.catalog_state == "populated"
            assert selected.selected_document_ids
            expected_index = {"dimensions": 0, "safety": 1, "warranty": 3}[key]
            assert selected.selected_document_ids == [str(document_ids[expected_index])]
            request = RetrievalRequest(
                sub_query_id=key,
                query=query,
                brand="Panasonic",
                product_model=pan_model if model_scoped else None,
                document_ids=selected.selected_document_ids,
                top_k=5,
            )
            outcome = await execute_retrieval_requests(
                [request], embedding_service=embedding, tuning=settings.pipeline_tuning
            )
            assert not outcome.errors, outcome.errors
            assert outcome.results[key]
            assert {row["document_id"] for row in outcome.results[key]} == set(
                selected.selected_document_ids
            )
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("DELETE FROM document_chunks WHERE id = ANY(:ids)"),
                {"ids": chunk_ids},
            )
            await session.execute(
                text("DELETE FROM knowledge_documents WHERE id = ANY(:ids)"),
                {"ids": document_ids},
            )
            await session.execute(
                text("DELETE FROM products WHERE id = :id"), {"id": product_id}
            )
            await session.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": user_id}
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.anyio
async def test_phase2_postgres_warranty_model_scoped_general_policy_real_fixture():
    """Warranty query with a concrete model must also pull the brand's general
    warranty policy (product_id IS NULL) and never return manual or other-brand chunks.
    """
    settings = get_settings()
    require = os.getenv("REQUIRE_POSTGRES_INTEGRATION") == "1"
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='public' AND table_name IN
                    ('users','products','knowledge_documents','document_chunks')""")
            )
            missing = {
                "users",
                "products",
                "knowledge_documents",
                "document_chunks",
            } - {row[0] for row in result}
        if missing:
            message = f"missing PostgreSQL tables: {sorted(missing)}"
            if require:
                pytest.fail(message)
            pytest.skip(message)
    except Exception as exc:
        if require:
            pytest.fail(f"PostgreSQL integration unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration unavailable: {exc}")

    suffix = uuid.uuid4().hex[:10]
    user_id = uuid.uuid4()
    pan_product_id = uuid.uuid4()
    lg_product_id = uuid.uuid4()
    pan_model = f"CU/CS-XU9BKH-8-{suffix}"
    lg_model = f"T2310VBTN-{suffix}"
    document_ids = [uuid.uuid4() for _ in range(4)]
    chunk_ids = [uuid.uuid4() for _ in range(4)]
    # index: 0 Panasonic manual, 1 Panasonic warranty (general), 2 LG warranty
    # (general), 3 LG manual (decoy)
    doc_specs = [
        (document_ids[0], pan_product_id, "manual", "Warranty_Policy_Panasonic"),
        (document_ids[1], None, "warranty_policy", "Warranty_Policy_Panasonic"),
        (document_ids[2], None, "warranty_policy", "Warranty_Policy_LG"),
        (document_ids[3], lg_product_id, "manual", "Warranty_Policy_LG"),
    ]
    contents = [
        "Hướng dẫn sử dụng máy Panasonic, không phải chính sách bảo hành.",
        "Chính sách bảo hành Panasonic: thời hạn bảo hành 12 tháng cho máy.",
        "Chính sách bảo hành LG: thời hạn bảo hành 24 tháng cho máy.",
        "Hướng dẫn sử dụng máy LG, không phải chính sách bảo hành.",
    ]
    metadatas = [
        {"doc_type": "manual", "brand": "Panasonic", "product_model": pan_model},
        {"doc_type": "warranty_policy", "brand": "Panasonic"},
        {"doc_type": "warranty_policy", "brand": "LG"},
        {"doc_type": "manual", "brand": "LG", "product_model": lg_model},
    ]
    embedding = DeterministicLocalEmbeddingService(settings)
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""INSERT INTO users (id,email,password_hash,role,full_name)
                    VALUES (:id,:email,'x','user','Warranty Scope')"""),
                {"id": user_id, "email": f"warranty-{suffix}@example.test"},
            )
            await session.execute(
                text("""INSERT INTO products
                    (id,model_code,name,category,manufacturer)
                    VALUES (:id,:model,:model,'air_conditioner','Panasonic'),
                           (:id2,:model2,:model2,'washing_machine','LG')"""),
                {
                    "id": pan_product_id,
                    "model": pan_model,
                    "id2": lg_product_id,
                    "model2": lg_model,
                },
            )
            for doc_id, product_id, doc_type, file_base in doc_specs:
                await session.execute(
                    text("""INSERT INTO knowledge_documents
                        (id,product_id,doc_type,file_name,file_path,status,progress,uploaded_by)
                        VALUES (:id,:product,
                        CAST(:doc_type AS knowledge_documents_doc_type_enum),
                        :file,:path,'completed',100,:user)"""),
                    {
                        "id": doc_id,
                        "product": product_id,
                        "doc_type": doc_type,
                        "file": f"{file_base}-{doc_id}.pdf",
                        "path": f"/tmp/warranty-{doc_id}.pdf",
                        "user": user_id,
                    },
                )
            vectors = (await embedding.embed(contents))["embedding"]
            for chunk_id, doc_id, content, metadata, vector in zip(
                chunk_ids, document_ids, contents, metadatas, vectors
            ):
                await session.execute(
                    text(
                        """INSERT INTO document_chunks
                        (id,document_id,chunk_index,content,embedding,metadata)
                        VALUES (:id,:doc,0,:content,CAST(:embedding AS vector),CAST(:metadata AS jsonb))"""
                    ),
                    {
                        "id": chunk_id,
                        "doc": doc_id,
                        "content": content,
                        "embedding": "[" + ",".join(map(str, vector)) + "]",
                        "metadata": json.dumps(metadata),
                    },
                )
            await session.commit()

        cache = await _warranty_scope_catalog(document_ids, pan_model, lg_model)
        query = "Chính sách bảo hành Panasonic: thời hạn bảo hành 12 tháng cho máy."
        selected = select_catalog_sources(
            QuerySubTask(
                sub_query_id="q1",
                query=query,
                intent=IntentType.WARRANTY,
                brand="Panasonic",
                product_model=pan_model,
                include_general_docs=True,
            ),
            cache,
            tuning=settings.pipeline_tuning,
        )
        assert selected.selected_document_ids == [str(document_ids[1])]
        request = RetrievalRequest(
            sub_query_id="q1",
            query=query,
            brand="Panasonic",
            product_model=pan_model,
            include_general_docs=True,
            document_ids=selected.selected_document_ids,
            top_k=5,
        )
        outcome = await execute_retrieval_requests(
            [request], embedding_service=embedding, tuning=settings.pipeline_tuning
        )
        assert not outcome.errors, outcome.errors
        rows = outcome.results["q1"]
        assert rows
        assert all(row["rrf_score"] > 0.0 for row in rows)
        assert {row["document_id"] for row in rows} == {str(document_ids[1])}
        assert all(row["doc_type"] == "warranty_policy" for row in rows)
        assert all("Panasonic" in row["content"] for row in rows)
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("DELETE FROM document_chunks WHERE id = ANY(:ids)"),
                {"ids": chunk_ids},
            )
            await session.execute(
                text("DELETE FROM knowledge_documents WHERE id = ANY(:ids)"),
                {"ids": document_ids},
            )
            await session.execute(
                text("DELETE FROM products WHERE id = ANY(:ids)"),
                {"ids": [pan_product_id, lg_product_id]},
            )
            await session.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": user_id}
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.anyio
async def test_hybrid_rrf_without_exact_keyword_keeps_vector_order_real_fixture():
    """Without an exact error keyword, vector relevance must lead fusion order."""
    settings = get_settings()
    require = os.getenv("REQUIRE_POSTGRES_INTEGRATION") == "1"
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text("""SELECT table_name FROM information_schema.tables
                    WHERE table_schema='public' AND table_name IN
                    ('users','products','knowledge_documents','document_chunks')""")
            )
            missing = {
                "users",
                "products",
                "knowledge_documents",
                "document_chunks",
            } - {row[0] for row in result}
        if missing:
            message = f"missing PostgreSQL tables: {sorted(missing)}"
            if require:
                pytest.fail(message)
            pytest.skip(message)
    except Exception as exc:
        if require:
            pytest.fail(f"PostgreSQL integration unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration unavailable: {exc}")

    suffix = uuid.uuid4().hex[:10]
    user_id = uuid.uuid4()
    product_id = uuid.uuid4()
    model = f"RRF-{suffix}"
    document_ids = [uuid.uuid4() for _ in range(4)]
    chunk_ids = [uuid.uuid4() for _ in range(4)]
    contents = [
        "nội dung hoàn toàn không chứa từ khóa truy vấn",
        "alpha hướng dẫn lắp đặt",
        "alpha hướng dẫn vệ sinh",
        "alpha hướng dẫn bảo trì",
    ]
    query_vector = [1.0] + [0.0] * 767
    vectors = [
        query_vector,
        [0.80, 0.60] + [0.0] * 766,
        [0.70, 0.71414284] + [0.0] * 766,
        [0.60, 0.80] + [0.0] * 766,
    ]
    embedding = DeterministicLocalEmbeddingService(settings)
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("""INSERT INTO users (id,email,password_hash,role,full_name)
                    VALUES (:id,:email,'x','user','RRF Ordering')"""),
                {"id": user_id, "email": f"rrf-{suffix}@example.test"},
            )
            await session.execute(
                text("""INSERT INTO products
                    (id,model_code,name,category,manufacturer)
                    VALUES (:id,:model,:model,'air_conditioner','TestBrand')"""),
                {"id": product_id, "model": model},
            )
            for doc_id in document_ids:
                await session.execute(
                    text(
                        """INSERT INTO knowledge_documents
                        (id,product_id,doc_type,file_name,file_path,status,progress,uploaded_by)
                        VALUES (:id,:product,'manual',:file,:path,'completed',100,:user)"""
                    ),
                    {
                        "id": doc_id,
                        "product": product_id,
                        "file": f"rrf-{doc_id}.pdf",
                        "path": f"/tmp/rrf-{doc_id}.pdf",
                        "user": user_id,
                    },
                )
            for chunk_id, doc_id, content, vector in zip(
                chunk_ids, document_ids, contents, vectors
            ):
                await session.execute(
                    text("""INSERT INTO document_chunks
                        (id,document_id,chunk_index,content,embedding,metadata)
                        VALUES (:id,:doc,0,:content,CAST(:embedding AS vector),
                        CAST(:metadata AS jsonb))"""),
                    {
                        "id": chunk_id,
                        "doc": doc_id,
                        "content": content,
                        "embedding": "[" + ",".join(map(str, vector)) + "]",
                        "metadata": json.dumps(
                            {
                                "doc_type": "manual",
                                "product_model": model,
                                "file_name": f"rrf-{doc_id}.pdf",
                                "page_number": 1,
                            }
                        ),
                    },
                )
            await session.commit()

        rows = await execute_hybrid_rrf_search(
            "alpha",
            product_model=model,
            document_ids=[str(doc_id) for doc_id in document_ids],
            exact_keyword=None,
            top_k=1,
            min_similarity=0.0,
            embedding_service=embedding,
            query_embedding=query_vector,
        )
        assert rows
        assert rows[0]["chunk_id"] == str(chunk_ids[0])
        assert rows[0]["vector_score"] == 1.0
    finally:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("DELETE FROM document_chunks WHERE id = ANY(:ids)"),
                {"ids": chunk_ids},
            )
            await session.execute(
                text("DELETE FROM knowledge_documents WHERE id = ANY(:ids)"),
                {"ids": document_ids},
            )
            await session.execute(
                text("DELETE FROM products WHERE id = :id"), {"id": product_id}
            )
            await session.execute(
                text("DELETE FROM users WHERE id = :id"), {"id": user_id}
            )
            await session.commit()
        await engine.dispose()


async def _warranty_scope_catalog(document_ids, pan_model, lg_model):
    specs = [
        (document_ids[0], "manual", "Panasonic", pan_model, "Manual_Panasonic"),
        (
            document_ids[1],
            "warranty_policy",
            "Panasonic",
            None,
            "Warranty_Policy_Panasonic",
        ),
        (document_ids[2], "warranty_policy", "LG", None, "Warranty_Policy_LG"),
        (document_ids[3], "manual", "LG", lg_model, "Manual_LG"),
    ]
    entries = [
        DocumentCatalogEntry(
            document_id=str(doc_id),
            file_name=f"{file_base}.pdf",
            normalized_file_name=f"{file_base}".casefold(),
            doc_type=doc_type,
            manufacturer=brand,
            brand=brand,
            product_model=model,
            category="appliance",
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        )
        for doc_id, doc_type, brand, model, file_base in specs
    ]
    cache = DocumentCatalogCache()
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:1001",
            generated_at=datetime.now(timezone.utc),
            total_documents=len(entries),
            retrieval_ready_count=len(entries),
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )
    return cache


async def _multidoctype_catalog(document_ids, pan_model, doc_types):
    entries = [
        DocumentCatalogEntry(
            document_id=str(doc_id),
            file_name=f"multi-Panasonic-{doc_type}.pdf",
            normalized_file_name=f"multi panasonic {doc_type}",
            doc_type=doc_type,
            manufacturer="Panasonic",
            brand="Panasonic",
            product_model=pan_model,
            category="air_conditioner",
            total_chunks=1,
            indexed_chunks=1,
            status="completed",
            retrieval_ready=True,
        )
        for doc_id, doc_type in zip(document_ids, doc_types)
    ]
    cache = DocumentCatalogCache()
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:1000",
            generated_at=datetime.now(timezone.utc),
            total_documents=len(entries),
            retrieval_ready_count=len(entries),
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=0, failed=0
            ),
            entries=entries,
        )
    )
    return cache


async def _catalog(document_ids, pan_model, philips_model):
    entries = []
    for index, (doc_id, brand, model, status) in enumerate(
        [
            (document_ids[0], "Panasonic", pan_model, "completed"),
            (document_ids[1], "Panasonic", pan_model, "processing"),
            (document_ids[2], "Panasonic", pan_model, "failed"),
            (document_ids[3], "Philips", philips_model, "completed"),
        ]
    ):
        entries.append(
            DocumentCatalogEntry(
                document_id=str(doc_id),
                file_name=f"phase2-{doc_id}.pdf",
                normalized_file_name=f"phase2 {brand.lower()} {model.lower()}",
                doc_type="manual",
                manufacturer=brand,
                brand=brand,
                product_model=model,
                category="air_conditioner" if brand == "Panasonic" else "fryer",
                total_chunks=1,
                indexed_chunks=1 if status == "completed" else 0,
                status=status,
                retrieval_ready=status == "completed",
            )
        )
    cache = DocumentCatalogCache()
    await cache.accept(
        DocumentCatalogSnapshot(
            version="txid:999",
            generated_at=datetime.now(timezone.utc),
            total_documents=4,
            retrieval_ready_count=2,
            operational_counts=CatalogOperationalCounts(
                pending=0, processing=1, failed=1
            ),
            entries=entries,
        )
    )
    return cache
