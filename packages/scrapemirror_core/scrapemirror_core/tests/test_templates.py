"""Tests for template system."""
import pytest
from scrapemirror_core.core.templates.schema import TemplateSchema, TemplateRegistry
from scrapemirror_core.core.templates.built_in import BUILT_IN_TEMPLATES


class TestTemplateSchema:
    def test_create_template(self):
        t = TemplateSchema(
            id="test-template",
            name="Test Template",
            description="A test scraper template",
            start_urls=["https://example.com"],
            allowed_domains=["example.com"],
        )
        assert t.id == "test-template"
        assert t.name == "Test Template"
        assert len(t.start_urls) == 1

    def test_to_dict_roundtrip(self):
        t = TemplateSchema(
            id="roundtrip-test",
            name="Roundtrip Test",
            start_urls=["https://example.com"],
            selectors={"title": "h1"},
        )
        d = t.to_dict()
        t2 = TemplateSchema.from_dict(d)
        assert t2.id == t.id
        assert t2.name == t.name
        assert t2.start_urls == t.start_urls
        assert t2.selectors == t.selectors

    def test_to_json_and_back(self):
        t = TemplateSchema(id="json-test", name="JSON Test", site_url="https://example.com")
        json_str = t.to_json()
        t2 = TemplateSchema.from_json(json_str)
        assert t2.id == t.id
        assert t2.name == t.name

    def test_fingerprint_stability(self):
        """Same template should produce same fingerprint."""
        t1 = TemplateSchema(id="fp-test", name="FP Test", start_urls=["https://a.com"])
        t2 = TemplateSchema(id="fp-test", name="FP Test", start_urls=["https://a.com"])
        assert t1.compute_fingerprint() == t2.compute_fingerprint()

    def test_fingerprint_changes_with_content(self):
        """Different content should produce different fingerprint."""
        t1 = TemplateSchema(id="fp-test", name="FP Test", start_urls=["https://a.com"])
        t2 = TemplateSchema(id="fp-test", name="FP Test", start_urls=["https://b.com"])
        assert t1.compute_fingerprint() != t2.compute_fingerprint()


class TestTemplateRegistry:
    def test_register_and_get(self):
        reg = TemplateRegistry()
        t = TemplateSchema(id="reg-test", name="Registry Test")
        reg.register(t)
        retrieved = reg.get("reg-test", "latest")
        assert retrieved is not None
        assert retrieved.id == "reg-test"

    def test_list_templates(self):
        reg = TemplateRegistry()
        for i in range(3):
            reg.register(TemplateSchema(id=f"t{i}", name=f"Template {i}", category="test"))
        all_templates = reg.list()
        assert len(all_templates) >= 3

    def test_list_by_category(self):
        reg = TemplateRegistry()
        reg.register(TemplateSchema(id="c1", name="C1", category="social"))
        reg.register(TemplateSchema(id="c2", name="C2", category="ecommerce"))
        social = reg.list(category="social")
        assert len(social) == 1
        assert social[0].id == "c1"

    def test_search(self):
        reg = TemplateRegistry()
        reg.register(TemplateSchema(id="s1", name="GitHub Scraper", tags=["github", "code"]))
        reg.register(TemplateSchema(id="s2", name="Twitter Scraper", tags=["twitter", "social"]))
        results = reg.search("github")
        assert len(results) >= 1
        assert any(t.id == "s1" for t in results)
        # First result should match
        assert results[0].id == "s1"


class TestBuiltInTemplates:
    def test_twitter_template_exists(self):
        assert "twitter-profile" in BUILT_IN_TEMPLATES
        t = BUILT_IN_TEMPLATES["twitter-profile"]
        assert "twitter" in t.tags
        assert t.category == "social"

    def test_reddit_template_exists(self):
        assert "reddit-subreddit" in BUILT_IN_TEMPLATES
        t = BUILT_IN_TEMPLATES["reddit-subreddit"]
        assert "reddit" in t.tags

    def test_amazon_template_exists(self):
        assert "amazon-product" in BUILT_IN_TEMPLATES
        t = BUILT_IN_TEMPLATES["amazon-product"]
        assert t.category == "ecommerce"

    def test_github_template_exists(self):
        assert "github-repo" in BUILT_IN_TEMPLATES
        t = BUILT_IN_TEMPLATES["github-repo"]
        assert "github" in t.tags

    def test_linkedin_template_exists(self):
        assert "linkedin-profile" in BUILT_IN_TEMPLATES
        t = BUILT_IN_TEMPLATES["linkedin-profile"]
        assert t.category == "professional"

    def test_all_templates_have_required_fields(self):
        for tid, t in BUILT_IN_TEMPLATES.items():
            assert t.id, f"{tid}: missing id"
            assert t.name, f"{tid}: missing name"
            assert t.start_urls is not None, f"{tid}: missing start_urls"
            assert t.selectors is not None, f"{tid}: missing selectors"
            assert t.stealth_config, f"{tid}: missing stealth_config"
