from backend.qito import capabilities, errors


def test_rate_limit_without_header_is_retryable_but_quota_is_not():
    assert errors.classify(429).retryable
    assert not errors.classify(429, "insufficient_quota").retryable


def test_model_metadata_requires_exact_model_match():
    import httpx

    capabilities.reset()
    try:
        catalog = {
            "data": [{
                "id": "a/b",
                "top_provider": {"max_completion_tokens": 100},
            }]
        }
        assert capabilities.fetch_openrouter(
            "https://example.test",
            httpx.MockTransport(lambda _: httpx.Response(200, json=catalog)),
        )
        assert capabilities.metadata("https://example.test", "a/b")["max_output"] == 100
        assert capabilities.metadata("https://example.test", "a/b:free") == {}
    finally:
        capabilities.reset()


def test_unknown_token_ceiling_does_not_clamp():
    assert capabilities.clamp(200_000, None) == 200_000
    assert capabilities.clamp(200_000, 10_000) == 10_000
