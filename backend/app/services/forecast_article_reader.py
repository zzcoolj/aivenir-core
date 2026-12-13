"""Fetch public HTML and extract its main article for the isolated experiment."""

import asyncio
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx
import trafilatura


async def public_url(url):
    parts = urlsplit(url)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or parts.username
        or parts.password
        or parts.port not in {None, 80, 443}
    ):
        raise ValueError("The source must be a public HTTP(S) webpage.")
    addresses = await asyncio.to_thread(
        socket.getaddrinfo, parts.hostname, parts.port or 443
    )
    if not addresses or any(
        not ipaddress.ip_address(a[4][0]).is_global for a in addresses
    ):
        raise ValueError("Local and private network sources are unavailable.")


class ForecastArticleReader:
    def __init__(self, transport=None, resolve=public_url):
        self.transport, self.resolve = transport, resolve
        self.documents = []

    async def read(self, urls):
        self.documents = []
        bodies = {}
        async with httpx.AsyncClient(
            transport=self.transport, timeout=20, follow_redirects=False
        ) as client:
            for url in urls:
                record = dict(
                    url=url,
                    status="failed",
                    parser=f"trafilatura/{trafilatura.__version__}",
                    raw_html="",
                    content="",
                    error=None,
                )
                self.documents.append(record)
                try:
                    current = url
                    for _ in range(6):
                        await self.resolve(current)
                        async with client.stream("GET", current) as response:
                            if response.is_redirect:
                                current = urljoin(current, response.headers["location"])
                                continue
                            response.raise_for_status()
                            if (
                                "html"
                                not in response.headers.get("content-type", "").lower()
                            ):
                                raise ValueError("The source is not an HTML page.")
                            parts, size = [], 0
                            async for block in response.aiter_bytes():
                                size += len(block)
                                if size > 5_000_000:
                                    raise ValueError("The page exceeds the 5 MB read limit.")
                                parts.append(block)
                            record.update(
                                final_url=current,
                                raw_html=b"".join(parts).decode(
                                    response.encoding or "utf-8", errors="replace"
                                ),
                            )
                            break
                    else:
                        raise ValueError("Too many redirects.")
                    body = await asyncio.to_thread(
                        trafilatura.extract,
                        record["raw_html"],
                        url=current,
                        include_comments=False,
                        include_tables=True,
                        favor_precision=True,
                    )
                    if not body:
                        raise ValueError("The article body could not be extracted.")
                    record.update(status="succeeded", content=body)
                except (httpx.HTTPError, ValueError, OSError) as exc:
                    record["error"] = (
                        str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                    )
                record.update(
                    html_chars=len(record["raw_html"]),
                    text_chars=len(record["content"]),
                )
                bodies[url] = record["content"]
        return bodies
