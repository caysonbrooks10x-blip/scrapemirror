"""Template schema — JSON/YAML schema for shareable scraper configurations."""
from __future__ import annotations

import hashlib
import json
import time
import logging
from typing import Any, Optional
from dataclasses import dataclass, field
from urllib.parse import urlparse

log = logging.getLogger(__name__)


@dataclass
class TemplateSchema:
    """
    Schema for shareable scraper templates.
    Defines a complete scraper configuration that can be exported/imported.
    """
    # Identity
    id: str
    name: str
    version: str = "1.0.0"
    description: str = ""

    # Meta
    author: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    category: str = "general"
    site_url: Optional[str] = None
    supports_incremental: bool = False

    # Configuration
    start_urls: list[str] = field(default_factory=list)
    allowed_domains: list[str] = field(default_factory=list)

    # Selectors
    selectors: dict[str, str] = field(default_factory=dict)
    pagination: dict[str, Any] = field(default_factory=dict)

    # Extraction
    extraction_type: str = "list"  # list | single | custom
    item_schema: dict = field(default_factory=dict)
    fields: list[dict] = field(default_factory=list)

    # Behavior
    stealth_config: dict = field(default_factory=lambda: {
        "rotate_user_agent": True,
        "randomize_viewport": True,
        "use_stealth_js": True,
    })
    rate_limit: float = 1.0
    max_depth: int = 1
    max_pages: int = 100

    # Output
    output_format: str = "json"
    deduplicate: bool = True
    deduplicate_key: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "tags": self.tags,
            "category": self.category,
            "site_url": self.site_url,
            "supports_incremental": self.supports_incremental,
            "start_urls": self.start_urls,
            "allowed_domains": self.allowed_domains,
            "selectors": self.selectors,
            "pagination": self.pagination,
            "extraction_type": self.extraction_type,
            "item_schema": self.item_schema,
            "fields": self.fields,
            "stealth_config": self.stealth_config,
            "rate_limit": self.rate_limit,
            "max_depth": self.max_depth,
            "max_pages": self.max_pages,
            "output_format": self.output_format,
            "deduplicate": self.deduplicate,
            "deduplicate_key": self.deduplicate_key,
        }

    @classmethod
    def from_dict(cls, data: dict) -> TemplateSchema:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_json(cls, json_str: str) -> TemplateSchema:
        return cls.from_dict(json.loads(json_str))

    def to_yaml(self) -> str:
        try:
            import yaml
            return yaml.dump(self.to_dict(), default_flow_style=False)
        except ImportError:
            return self.to_json()

    @classmethod
    def from_yaml(cls, yaml_str: str) -> TemplateSchema:
        try:
            import yaml
            return cls.from_dict(yaml.safe_load(yaml_str))
        except ImportError:
            raise ImportError("PyYAML not installed")

    def compute_fingerprint(self) -> str:
        """Stable hash of template content for deduplication."""
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()[:16]


class TemplateRegistry:
    """
    Local registry of templates — supports import, export, versioning.
    Acts as the local equivalent of the Apify actor marketplace.
    """

    def __init__(self, storage_path: Optional[str] = None):
        self.storage_path = storage_path or "./templates"
        self._templates: dict[str, TemplateSchema] = {}

    def register(self, template: TemplateSchema) -> None:
        key = f"{template.id}:{template.version}"
        self._templates[key] = template
        log.info(f"template_registry: registered {template.name} v{template.version}")

    def get(self, template_id: str, version: str = "latest") -> Optional[TemplateSchema]:
        if version == "latest":
            matching = [k for k in self._templates if k.startswith(f"{template_id}:")]
            if not matching:
                return None
            matching.sort(key=lambda x: x.split(":")[1], reverse=True)
            return self._templates[matching[0]]
        return self._templates.get(f"{template_id}:{version}")

    def list(self, category: Optional[str] = None, tags: Optional[list[str]] = None) -> list[TemplateSchema]:
        results = list(self._templates.values())
        if category:
            results = [t for t in results if t.category == category]
        if tags:
            results = [t for t in results if any(tag in t.tags for tag in tags)]
        return sorted(results, key=lambda t: t.name)

    def search(self, query: str) -> list[TemplateSchema]:
        q = query.lower()
        return [
            t for t in self._templates.values()
            if q in t.name.lower()
            or q in t.description.lower()
            or (t.site_url and q in t.site_url.lower())
            or any(q in tag for tag in t.tags)
        ]

    def export(self, template_id: str, version: Optional[str] = None,
               format: str = "json") -> Optional[str]:
        t = self.get(template_id, version or "latest")
        if not t:
            return None
        if format == "yaml":
            return t.to_yaml()
        return t.to_json()

    def import_from_url(self, url: str) -> Optional[TemplateSchema]:
        """Import template from a remote URL."""
        import httpx
        import yaml
        try:
            resp = httpx.get(url, timeout=30)
            resp.raise_for_status()
            if url.endswith(".yaml") or url.endswith(".yml"):
                t = TemplateSchema.from_yaml(resp.text)
            else:
                t = TemplateSchema.from_json(resp.text)
            self.register(t)
            return t
        except Exception as e:
            log.error(f"template_registry: import from {url} failed — {e}")
            return None

    def load_from_file(self, path: str) -> Optional[TemplateSchema]:
        """Load a template from a local file."""
        with open(path) as f:
            content = f.read()
        if path.endswith(".yaml") or path.endswith(".yml"):
            t = TemplateSchema.from_yaml(content)
        else:
            t = TemplateSchema.from_json(content)
        self.register(t)
        return t

    def save(self, path: Optional[str] = None) -> None:
        """Persist registry to disk."""
        path = path or self.storage_path
        data = {f"{t.id}:{t.version}": t.to_dict() for t in self._templates.values()}
        with open(f"{path}/registry.json", "w") as f:
            json.dump(data, f, indent=2)


class TemplateLoader:
    """
    Convert a TemplateSchema into actual scrape configuration
    that can be used by ScrapeMirror's extraction engine.
    """

    @staticmethod
    def to_extraction_config(template: TemplateSchema) -> dict:
        """Convert a template to an extraction engine configuration."""
        return {
            "selectors": template.selectors,
            "pagination": template.pagination,
            "extraction_type": template.extraction_type,
            "fields": template.fields,
            "max_depth": template.max_depth,
            "max_pages": template.max_pages,
            "stealth_config": template.stealth_config,
        }

    @staticmethod
    def to_scrape_job(template: TemplateSchema) -> dict:
        """Convert a template to a complete scrape job payload."""
        return {
            "urls": template.start_urls,
            "allowed_domains": template.allowed_domains,
            "extraction_config": TemplateLoader.to_extraction_config(template),
            "output_format": template.output_format,
            "deduplicate": template.deduplicate,
            "deduplicate_key": template.deduplicate_key,
        }

    @staticmethod
    def infer_from_url(url: str) -> TemplateSchema:
        """Create a basic template by inferring from URL structure."""
        parsed = urlparse(url)
        domain = parsed.netloc.replace("www.", "")
        path_parts = [p for p in parsed.path.strip("/").split("/") if p]

        category = "general"
        if any(x in domain for x in ["amazon", "ebay", "shop"]):
            category = "ecommerce"
        elif any(x in domain for x in ["twitter", "x.com", "reddit", "linkedin"]):
            category = "social"
        elif any(x in domain for x in ["github", "gitlab"]):
            category = "code"

        name = domain.split(".")[0].title()
        if path_parts:
            name = f"{name} - {path_parts[-1].replace('-', ' ').title()}"

        return TemplateSchema(
            id=f"template-{domain.replace('.', '-')}",
            name=name,
            description=f"Auto-generated template for {domain}",
            site_url=f"https://{domain}",
            start_urls=[url],
            allowed_domains=[domain],
            category=category,
            tags=["auto-generated", category],
        )
