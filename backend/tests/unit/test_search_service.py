"""Web-search provider contracts. Network access is always mocked."""

import json

import httpx
import pytest

from app.services.search_service import SearchService


@pytest.mark.asyncio
async def test_tavily_is_pure_retrieval_and_formats_evidence():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "request_id": "tavily-request",
                "results": [
                    {
                        "title": "Official update",
                        "url": "https://example.test/update",
                        "content": "A verifiable event occurred.",
                        "published_date": "2025-01-04",
                    },
                    {
                        "title": "Boundary duplicate",
                        "url": "https://example.test/boundary",
                        "content": "Must belong to the next half-open window.",
                        "published_date": "2025-01-07",
                    },
                ],
            },
        )

    service = SearchService(
        provider="tavily",
        api_key="tavily-test",
        transport=httpx.MockTransport(handler),
    )
    response = await service.search_and_analyze_time_bounded(
        query="example topic",
        time_window_start="2025-01-01",
        time_window_end="2025-01-07",
        max_results=3,
    )

    payload = json.loads(seen[0].content)
    assert seen[0].url == "https://api.tavily.com/search"
    assert seen[0].headers["authorization"] == "Bearer tavily-test"
    assert payload["include_answer"] is False
    assert payload["include_raw_content"] is False
    assert payload["search_depth"] == "advanced"
    assert payload["chunks_per_source"] == 3
    assert payload["topic"] == "news"
    assert payload["start_date"] == "2025-01-01"
    assert payload["end_date"] == "2025-01-07"
    assert payload["include_published_date"] is True
    assert payload["filter_by_published_date"] is True
    assert response.success and response.metadata["provider"] == "tavily"
    assert response.metadata["search_depth"] == "advanced"
    assert response.metadata["topic"] == "news"
    assert response.search_results[0].published_date == "2025-01-04"
    assert len(response.search_results) == 1
    assert "[Source 1] Official update" in response.content
    assert "https://example.test/update" in response.content
    assert response.input_tokens == response.output_tokens == 0


@pytest.mark.asyncio
async def test_exa_is_selectable_and_uses_its_own_key():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "requestId": "exa-request",
                "results": [
                    {
                        "title": "Historical report",
                        "url": "https://example.test/report",
                        "text": "Reported evidence.",
                        "publishedDate": "2024-12-20",
                    }
                ],
            },
        )

    service = SearchService(
        provider="exa",
        api_key="exa-test",
        transport=httpx.MockTransport(handler),
    )
    response = await service.search_and_analyze_time_bounded(
        query="example topic",
        time_window_start="2024-12-01",
        time_window_end="2024-12-31",
    )

    payload = json.loads(seen[0].content)
    assert seen[0].url == "https://api.exa.ai/search"
    assert seen[0].headers["x-api-key"] == "exa-test"
    assert "api_key" not in payload
    assert payload["startPublishedDate"] == "2024-12-01T00:00:00.000Z"
    assert payload["endPublishedDate"] == "2024-12-31T23:59:59.999Z"
    assert response.success and response.metadata["provider"] == "exa"
    assert response.search_results[0].published_date == "2024-12-20"


@pytest.mark.asyncio
async def test_provider_errors_do_not_expose_response_body():
    service = SearchService(
        provider="tavily",
        api_key="tavily-test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(401, text="secret provider error")
        ),
    )

    response = await service.search_and_analyze("private query")

    assert not response.success
    assert response.error == "Search provider returned HTTP 401"
    assert "secret" not in response.error


def test_missing_provider_key_fails_without_borrowing_a_model_key():
    with pytest.raises(ValueError, match="TAVILY_API_KEY"):
        SearchService(provider="tavily", api_key="")
    with pytest.raises(ValueError, match="EXA_API_KEY"):
        SearchService(provider="exa", api_key="")


@pytest.mark.asyncio
async def test_english_search_formats_evidence_in_english():
    service = SearchService(
        provider="tavily",
        api_key="tavily-test",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Official update",
                            "url": "https://example.test/update",
                            "content": "Verified evidence.",
                            "published_date": "2026-01-02",
                        }
                    ]
                },
            )
        ),
    )

    response = await service.search_and_analyze("topic", language="en")

    assert "[Source 1] Official update" in response.content
    assert "Published: 2026-01-02" in response.content
    assert "Excerpt: Verified evidence." in response.content
