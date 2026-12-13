"""
Source Service - Information Source Management Service

Source references for management nodes, including:
- Save search results to the Source table
- List of sources of query nodes
- Supports multiple types of information sources (search_engine, news_api, official)
"""

import logging
from datetime import datetime
from typing import Optional, List, Dict, Any
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.db import models
from app.db.models import generate_uuid
from app.services.search_service import SearchResult

logger = logging.getLogger(__name__)


@dataclass
class SourceInfo:
    """Source information (used for API return)"""
    id: str
    source_type: str  # 'news_api' | 'search_engine' | 'official'
    provider: str     # 'tavily' | 'exa' | legacy providers
    url: str
    title: str
    source_name: Optional[str]
    published_at: Optional[datetime]
    snippet: Optional[str]
    relevance_score: float


class SourceService:
    """
    Information Source Management Service

    Responsibilities:
    - Save the search results as a Source record
    - Query the source associated with the query node
    - Manage project information source configuration
    """

    def save_sources_for_node(
        self,
        db: Session,
        node_id: str,
        search_results: List[SearchResult],
        source_type: str = "search_engine",
        provider: str = "tavily",
        relevance_scores: Optional[List[float]] = None,
    ) -> List[models.Source]:
        """
        Save the search results as the source record for the node.

        Args:
            db: Database session
            node_id: Associated node ID.
            search_results: Search result list
            source_type: Source type ('news_api', 'search_engine', 'official')
            provider: Information source provider ('tavily', 'exa', ...)
            relevance_scores: List of optional correlation score lists

        Returns:
            List of Source objects created
        """
        if not search_results:
            return []

        sources = []
        for i, result in enumerate(search_results):
            # Calculate correlation score
            score = 0.0
            if relevance_scores and i < len(relevance_scores):
                score = relevance_scores[i]
            else:
                # Defaultly decreases the score in descending order.
                score = max(0.0, 1.0 - (i * 0.1))

            # Try parsing the release date.
            published_at = None
            if result.published_date:
                try:
                    # Try common formats
                    for fmt in ["%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"]:
                        try:
                            published_at = datetime.strptime(result.published_date, fmt)
                            break
                        except ValueError:
                            continue
                except Exception:
                    pass

            # Extract source_name from URL.
            source_name = self._extract_source_name(result.url)

            source = models.Source(
                id=generate_uuid(),
                node_id=node_id,
                source_type=source_type,
                provider=provider,
                url=result.url,
                title=result.title,
                source_name=source_name,
                published_at=published_at,
                snippet=result.snippet,
                relevance_score=score,
                created_at=datetime.utcnow(),
            )
            db.add(source)
            sources.append(source)

        db.commit()
        logger.info(f"Saved {len(sources)} sources for node {node_id}")
        return sources

    def get_sources_for_node(
        self,
        db: Session,
        node_id: str,
    ) -> List[SourceInfo]:
        """
        Get all sources of nodes

        Args:
            db: Database session
            node_id: Node ID

        Returns:
            Source Information List
        """
        sources = db.query(models.Source).filter(
            models.Source.node_id == node_id
        ).order_by(
            models.Source.relevance_score.desc()
        ).all()

        return [
            SourceInfo(
                id=s.id,
                source_type=s.source_type,
                provider=s.provider,
                url=s.url,
                title=s.title,
                source_name=s.source_name,
                published_at=s.published_at,
                snippet=s.snippet,
                relevance_score=s.relevance_score or 0.0,
            )
            for s in sources
        ]

    def get_sources_for_nodes(
        self,
        db: Session,
        node_ids: List[str],
    ) -> Dict[str, List[SourceInfo]]:
        """
        Batch to obtain the source of multiple nodes

        Args:
            db: Database session
            node_ids: Node ID list

        Returns:
            {node_id: [SourceInfo, ...], ...}
        """
        if not node_ids:
            return {}

        sources = db.query(models.Source).filter(
            models.Source.node_id.in_(node_ids)
        ).order_by(
            models.Source.relevance_score.desc()
        ).all()

        result: Dict[str, List[SourceInfo]] = {nid: [] for nid in node_ids}
        for s in sources:
            if s.node_id in result:
                result[s.node_id].append(SourceInfo(
                    id=s.id,
                    source_type=s.source_type,
                    provider=s.provider,
                    url=s.url,
                    title=s.title,
                    source_name=s.source_name,
                    published_at=s.published_at,
                    snippet=s.snippet,
                    relevance_score=s.relevance_score or 0.0,
                ))

        return result

    def delete_sources_for_node(
        self,
        db: Session,
        node_id: str,
    ) -> int:
        """
        Delete all sources of nodes

        Args:
            db: Database session
            node_id: Node ID

        Returns:
            Number of records removed
        """
        count = db.query(models.Source).filter(
            models.Source.node_id == node_id
        ).delete()
        db.commit()
        return count

    def _extract_source_name(self, url: str) -> Optional[str]:
        """
        Extract the source name from URL.

        For example:
        - https://www.reuters.com/... -> Reuters
        - https://www.bloomberg.com/... -> Bloomberg
        - https://finance.sina.com.cn/... -> Sina Finance
        """
        if not url:
            return None

        try:
            from urllib.parse import urlparse
            parsed = urlparse(url)
            domain = parsed.netloc.lower()

            # Remove www prefix
            if domain.startswith("www."):
                domain = domain[4:]

            # Visible source map
            source_map = {
                "reuters.com": "Reuters",
                "bloomberg.com": "Bloomberg",
                "wsj.com": "Wall Street Journal",
                "ft.com": "Financial Times",
                "nytimes.com": "New York Times",
                "bbc.com": "BBC",
                "cnn.com": "CNN",
                "theguardian.com": "The Guardian",
                "finance.sina.com.cn": "The New Wave.",
                "finance.qq.com": "I'm going to make money.",
                "163.com": "NetEase",
                "sohu.com": "Sohu",
                "36kr.com": "Thirty-six krypton.",
                "jiemian.com": "Interface News",
                "caixin.com": "Caixin",
                "yicai.com": "First Finance",
                "eastmoney.com": "East wealth.",
                "thepaper.cn": "Pangpai News",
            }

            for key, name in source_map.items():
                if key in domain:
                    return name

            # Default Use Domain Name Subject
            parts = domain.split(".")
            if len(parts) >= 2:
                return parts[-2].capitalize()
            return domain.capitalize()

        except Exception:
            return None


# Global instance
_source_service: Optional[SourceService] = None


def get_source_service() -> SourceService:
    """Get SourceService single instance"""
    global _source_service
    if _source_service is None:
        _source_service = SourceService()
    return _source_service
