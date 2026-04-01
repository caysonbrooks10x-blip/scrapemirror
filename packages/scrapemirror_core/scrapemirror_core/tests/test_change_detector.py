"""Tests for change detection."""
import pytest
from scrapemirror_core.incremental.crawler import ChangeDetector, ChangeType, Change


class TestChangeDetector:
    def setup_method(self):
        self.detector = ChangeDetector()

    def test_first_fetch_is_added(self):
        """First data for a URL should be detected as ADDED."""
        change = self.detector.detect("https://example.com", {"title": "Example"})
        assert change.change_type == ChangeType.ADDED
        assert change.new_data["title"] == "Example"
        assert change.old_data is None

    def test_unchanged_detected(self):
        """Unchanged data should be detected as UNCHANGED."""
        self.detector.detect("https://example.com", {"title": "Example"})
        change = self.detector.detect("https://example.com", {"title": "Example"})
        assert change.change_type == ChangeType.UNCHANGED

    def test_modified_detected(self):
        """Modified data should be detected as MODIFIED."""
        self.detector.detect("https://example.com", {"title": "Example", "price": "$10"})
        change = self.detector.detect("https://example.com", {"title": "Example", "price": "$15"})
        assert change.change_type == ChangeType.MODIFIED
        assert change.old_data["price"] == "$10"
        assert change.new_data["price"] == "$15"

    def test_new_field_detected(self):
        """New field appearing should be detected as MODIFIED."""
        self.detector.detect("https://example.com", {"title": "Example"})
        change = self.detector.detect("https://example.com", {"title": "Example", "rating": "4.5"})
        assert change.change_type == ChangeType.MODIFIED
        assert "rating" in change.changed_fields

    def test_nested_field_tracking(self):
        """Nested field changes should be tracked when field_paths is set."""
        detector = ChangeDetector(field_paths=["price.current", "title"])
        detector.detect("https://example.com", {
            "title": "Product",
            "price": {"current": 100, "was": 120}
        })
        change = detector.detect("https://example.com", {
            "title": "Product",
            "price": {"current": 90, "was": 120}
        })
        assert change.change_type == ChangeType.MODIFIED
        assert "price.current" in change.changed_fields

    def test_get_nested(self):
        """_get_nested should extract nested values correctly."""
        data = {"a": {"b": {"c": 123}}}
        assert self.detector._get_nested(data, "a.b.c") == 123
        assert self.detector._get_nested(data, "a.b") == {"c": 123}
        assert self.detector._get_nested(data, "a.x") is None
