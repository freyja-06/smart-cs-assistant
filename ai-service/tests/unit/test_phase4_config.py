"""Phase 4 tuning YAML loading and nested environment overrides."""

from app.config import PIPELINE_TUNING_YAML_PATH, Settings


def test_pipeline_tuning_yaml_is_authoritative_and_matches_g4_defaults():
    settings = Settings(_env_file=None)
    tuning = settings.pipeline_tuning

    assert PIPELINE_TUNING_YAML_PATH.is_file()
    assert tuning.max_query_chars == 10_000
    assert tuning.rrf_k == 60
    assert tuning.rrf_vector_weight == 1.0
    assert tuning.rrf_fts_weight == 0.8
    assert tuning.rrf_exact_keyword_boost == 1.5
    assert tuning.min_sim_model_scoped == 0.45
    assert tuning.min_sim_brand_scoped == 0.50
    assert tuning.min_sim_unscoped == 0.65
    assert tuning.min_evidence_rrf_score == 0.015
    assert tuning.max_chunks_per_subquery == 5
    assert tuning.max_total_context_chunks == 8
    assert tuning.conflict_detection_enabled is True
    assert tuning.pgvector_iterative_scan == "relaxed_order"


def test_nested_env_override_uses_double_underscore(monkeypatch):
    monkeypatch.setenv("PIPELINE_TUNING__RRF_K", "45")
    monkeypatch.setenv("PIPELINE_TUNING__RRF_FTS_WEIGHT", "1.2")

    settings = Settings(_env_file=None)

    assert settings.pipeline_tuning.rrf_k == 45
    assert settings.pipeline_tuning.rrf_fts_weight == 1.2
