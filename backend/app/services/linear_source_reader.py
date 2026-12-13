"""Read provider-extracted article text without changing shared search behavior."""
import httpx
from app.services.linear_input_sources import source_key


class LinearSourceReader:
    def __init__(self, search_service):
        self.search = search_service

    async def read(self, urls: list[str]) -> dict[str, str]:
        if not urls:
            return {}
        try:
            return await self._read(urls)
        except (httpx.HTTPError, ValueError) as exc:
            raise ValueError('Article body retrieval failed') from exc

    async def _read(self, urls):
        if self.search.provider == 'tavily':
            data = await self.search._post_json('https://api.tavily.com/extract',
                {'urls': urls, 'extract_depth': 'advanced', 'format': 'text'},
                headers={'Authorization': f'Bearer {self.search.api_key}'})
            field = 'raw_content'
        else:
            data = await self.search._post_json('https://api.exa.ai/contents',
                {'urls': urls, 'text': True}, headers={'x-api-key': self.search.api_key})
            field = 'text'
        by_key = {source_key(row['url']): row.get(field, '').strip()
                  for row in data.get('results', []) if row.get('url') and isinstance(row.get(field), str)}
        return {url: by_key.get(source_key(url), '') for url in urls}
