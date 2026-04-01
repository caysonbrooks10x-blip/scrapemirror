"""Ollama local LLM extraction engine — AI-powered scraping for any site."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional, Any
from dataclasses import dataclass
import httpx

log = logging.getLogger(__name__)


@dataclass
class ExtractionResult:
    success: bool
    data: Optional[dict]
    model_used: str
    latency_ms: float
    error: Optional[str] = None
    fallback_used: bool = False


# System prompt for extraction
EXTRACTION_SYSTEM_PROMPT = """You are an expert web data extraction AI. Your job is to extract structured data from raw HTML or text content.

Extract ONLY the data requested. Be precise and return valid JSON matching the schema.
If data is not found, return null for that field, NOT empty strings.
If the page contains no relevant data, return an empty object {}.
Do not make up data. Do not add explanations. Return ONLY JSON."""


# Example extraction schemas by site type
SCHEMA_TEMPLATES = {
    "product": {
        "type": "object",
        "fields": {
            "title": "string — product name",
            "price": "string — current price with currency",
            "rating": "number — star rating out of 5",
            "description": "string — product description",
            "features": "array of strings — key product features",
            "reviews_count": "number — total number of reviews",
            "availability": "string — stock status",
            "images": "array of strings — image URLs",
        }
    },
    "article": {
        "type": "object",
        "fields": {
            "title": "string — article headline",
            "author": "string — author name",
            "date": "string — publication date",
            "content": "string — main article content",
            "read_time": "number — estimated reading time in minutes",
            "tags": "array of strings — topic tags",
            "images": "array of strings — image URLs",
        }
    },
    "job": {
        "type": "object",
        "fields": {
            "title": "string — job title",
            "company": "string — company name",
            "location": "string — job location",
            "salary": "string — salary range if available",
            "description": "string — full job description",
            "requirements": "array of strings — key requirements",
            "posted_date": "string — when the job was posted",
            "remote": "boolean — is this a remote job",
        }
    },
    "profile": {
        "type": "object",
        "fields": {
            "name": "string — full name",
            "username": "string — username or handle",
            "bio": "string — biography or description",
            "location": "string — location",
            "followers": "number — follower count",
            "following": "number — following count",
            "verified": "boolean — is this account verified",
        }
    },
    "generic": {
        "type": "object",
        "fields": {
            "title": "string — page title or headline",
            "content": "string — main content",
            "metadata": "object — any other relevant structured data",
        }
    },
}


class OllamaExtractor:
    """
    Local LLM-powered extraction using Ollama.
    No API keys, no costs — runs entirely on your own hardware.
    """

    DEFAULT_MODEL = "qwen2.5:7b"
    VISION_MODEL = "llava:7b"
    OLLAMA_BASE = "http://localhost:11434"

    def __init__(
        self,
        base_url: str = OLLAMA_BASE,
        model: str = DEFAULT_MODEL,
        timeout: float = 120.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout),
            )
        return self._client

    async def close(self):
        if self._client:
            await self._client.aclose()
            self._client = None

    async def is_available(self) -> bool:
        """Check if Ollama is running and model is available."""
        try:
            client = await self._get_client()
            resp = await client.get("/api/tags")
            if resp.status_code != 200:
                return False
            models = resp.json().get("models", [])
            model_names = [m["name"] for m in models]
            return any(self.model in m for m in model_names)
        except Exception:
            return False

    async def extract(
        self,
        html: str,
        schema: Optional[dict] = None,
        schema_type: str = "generic",
        instructions: Optional[str] = None,
    ) -> ExtractionResult:
        """
        Extract structured data from HTML using local LLM.

        Args:
            html: Raw HTML content
            schema: Optional custom JSON schema
            schema_type: Pre-built schema type (product/article/job/profile/generic)
            instructions: Natural language extraction instructions
        """
        start = time.time()

        # Build schema string
        if schema:
            import json
            schema_str = json.dumps(schema, indent=2)
        else:
            import json
            template = SCHEMA_TEMPLATES.get(schema_type, SCHEMA_TEMPLATES["generic"])
            schema_str = json.dumps(template, indent=2)

        # Clean HTML for prompt
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        text_content = soup.get_text(separator=" ", strip=True)[:8000]

        user_prompt = f"""Extract data from this web page content.

SCHEMA (extract fields matching these names/types):
{schema_str}

PAGE CONTENT:
{text_content}

"""
        if instructions:
            user_prompt += f"\nAdditional instructions: {instructions}\n"

        user_prompt += "\n\nReturn ONLY valid JSON matching the schema above."

        try:
            client = await self._get_client()

            # Check if model supports vision (for HTML, text mode is used)
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {
                    "temperature": 0.1,
                    "num_predict": 2048,
                },
            }

            resp = await client.post("/api/chat", json=payload)
            resp.raise_for_status()
            result = resp.json()

            content = result.get("message", {}).get("content", "")
            latency_ms = (time.time() - start) * 1000

            # Parse JSON from response
            import json
            data = self._parse_json(content)
            if data is not None:
                return ExtractionResult(
                    success=True,
                    data=data,
                    model_used=self.model,
                    latency_ms=latency_ms,
                )
            else:
                return ExtractionResult(
                    success=False,
                    data=None,
                    model_used=self.model,
                    latency_ms=latency_ms,
                    error="Failed to parse JSON from LLM response",
                )

        except Exception as e:
            latency_ms = (time.time() - start) * 1000
            log.error(f"ollama_extractor: extraction failed — {e}")
            return ExtractionResult(
                success=False,
                data=None,
                model_used=self.model,
                latency_ms=latency_ms,
                error=str(e),
            )

    async def extract_with_fallback(
        self,
        html: str,
        schema_type: str = "generic",
        instructions: Optional[str] = None,
    ) -> ExtractionResult:
        """Try extraction with fallback to BeautifulSoup if Ollama fails."""
        # Try Ollama first
        result = await self.extract(html, schema_type=schema_type, instructions=instructions)
        if result.success:
            return result

        # Fallback to BeautifulSoup
        return self._fallback_bs4(html, schema_type)

    def _fallback_bs4(self, html: str, schema_type: str) -> ExtractionResult:
        """Simple BeautifulSoup fallback when LLM is unavailable."""
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")

        data = {}
        if schema_type == "product":
            data = {
                "title": soup.select_one("h1, [data-testid='productTitle'], .product-title") or soup.title,
                "price": soup.select_one(".a-price .a-offscreen, [class*='price']"),
                "description": soup.select_one("[id*='description'], .description"),
            }
        elif schema_type == "article":
            data = {
                "title": soup.select_one("h1, .headline, article h1") or soup.title,
                "content": soup.select_one("article, [class*='content'], .post-content"),
                "author": soup.select_one("[rel='author'], .author, .byline"),
            }
        else:
            data = {
                "title": soup.title.string if soup.title else None,
                "content": soup.get_text(strip=True)[:2000],
            }

        return ExtractionResult(
            success=True,
            data={k: (v.get_text(strip=True) if hasattr(v, 'get_text') else str(v)) for k, v in data.items() if v},
            model_used="beautifulsoup-fallback",
            latency_ms=0.0,
            fallback_used=True,
        )

    def _parse_json(self, content: str) -> Optional[dict]:
        """Extract JSON from LLM response, handling markdown code blocks."""
        import json
        content = content.strip()
        if content.startswith("```"):
            lines = content.splitlines()
            content = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Try extracting JSON from within the text
            start = content.find("{")
            end = content.rfind("}") + 1
            if start >= 0 and end > start:
                try:
                    return json.loads(content[start:end])
                except json.JSONDecodeError:
                    pass
        return None


class OllamaConnectionPool:
    """Connection pool for high-volume Ollama extraction."""

    def __init__(self, extractors: list[OllamaExtractor], max_concurrent: int = 5):
        self.extractors = extractors
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._lock = asyncio.Lock()
        _index = 0

    async def extract(
        self,
        html: str,
        schema_type: str = "generic",
        instructions: Optional[str] = None,
    ) -> ExtractionResult:
        """Extract using next available extractor."""
        async with self._semaphore:
            extractor = self.extractors[0]
            return await extractor.extract_with_fallback(
                html, schema_type=schema_type, instructions=instructions
            )
