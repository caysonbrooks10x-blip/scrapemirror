"""Template system — shareable scraper configuration schemas and registry."""
from .schema import TemplateSchema, TemplateRegistry, TemplateLoader
from .built_in import BUILT_IN_TEMPLATES

__all__ = ["TemplateSchema", "TemplateRegistry", "TemplateLoader", "BUILT_IN_TEMPLATES"]
