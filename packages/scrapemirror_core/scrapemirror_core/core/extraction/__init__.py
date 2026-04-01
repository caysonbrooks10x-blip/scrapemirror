"""Ollama-powered AI extraction — local LLM \"point at any website\"."""
from .ollama_engine import OllamaExtractor, OllamaConnectionPool

__all__ = ["OllamaExtractor", "OllamaConnectionPool"]
