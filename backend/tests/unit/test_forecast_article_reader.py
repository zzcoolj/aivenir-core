"""Offline checks for main-article parsing and public-source boundaries."""

import socket
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services.forecast_article_reader import ForecastArticleReader, public_url

PARAGRAPH = (
    "The organizer announced a gathering in the city on Saturday. "
    "The announcement describes the meeting point and route, but does not establish "
    "that the event occurred or caused property damage. Residents can inspect the original notice."
)
CONDITION = "If the route changes, the notice will be updated. Police have not confirmed any violence."
HTML = (
    "<html><head><title>Event notice</title></head><body><nav>HOME LOGIN NAVIGATION</nav>"
    "<article><h1>Event notice</h1><p>"
    + PARAGRAPH
    + "</p><h2>Conditions</h2><p>"
    + CONDITION
    + "</p></article>"
    "<aside>"
    + '<a href="/shop">UNRELATED SHOPPING RECOMMENDATION</a>' * 30
    + "</aside>"
    "<footer>COOKIE SETTINGS</footer></body></html>"
)


@pytest.mark.asyncio
async def test_parser_keeps_article_and_conditions_without_navigation_or_recommendations():
    reader = ForecastArticleReader(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, headers={"Content-Type": "text/html"}, text=HTML
            )
        ),
        resolve=AsyncMock(),
    )
    result = await reader.read(["https://example.org/article"])
    body = result["https://example.org/article"]
    assert PARAGRAPH in body and CONDITION in body and "Conditions" in body
    assert "UNRELATED SHOPPING" not in body and "COOKIE SETTINGS" not in body
    assert "NAVIGATION" not in body
    assert reader.documents[0]["raw_html"] == HTML
    assert reader.documents[0]["status"] == "succeeded"


@pytest.mark.asyncio
async def test_read_failure_is_explicit_and_does_not_replace_with_unparsed_page():
    reader = ForecastArticleReader(
        transport=httpx.MockTransport(lambda r: httpx.Response(403)),
        resolve=AsyncMock(),
    )
    assert await reader.read(["https://example.org/blocked"]) == {
        "https://example.org/blocked": ""
    }
    assert reader.documents[0]["status"] == "failed"
    assert reader.documents[0]["error"] == "HTTPStatusError"


@pytest.mark.asyncio
async def test_redirect_cannot_fetch_private_destination():
    requests = []

    def transport(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://127.0.0.1/private"})

    async def resolve(url):
        if "127.0.0.1" in url:
            raise ValueError("不读取本机或内网来源")

    reader = ForecastArticleReader(
        transport=httpx.MockTransport(transport), resolve=resolve
    )
    await reader.read(["https://example.org/redirect"])
    assert requests == ["https://example.org/redirect"]
    assert reader.documents[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_nonpublic_dns_is_rejected(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))],
    )
    with pytest.raises(ValueError, match="Local and private network sources"):
        await public_url("https://example.org/article")
