"""Tests for proxy scraper."""
import pytest
from scrapemirror_core.core.proxy_scraper.scraper import ProxyScraper, ScrapedProxy, free_proxy_sources


class TestScrapedProxy:
    def test_proxy_url_property(self):
        p = ScrapedProxy(ip="192.168.1.1", port=8080, protocol="http")
        assert p.url == "http://192.168.1.1:8080"

    def test_proxy_url_https(self):
        p = ScrapedProxy(ip="192.168.1.1", port=443, protocol="https")
        assert p.url == "https://192.168.1.1:443"


class TestProxyScraper:
    def test_sources_defined(self):
        """All proxy sources should be defined."""
        assert len(free_proxy_sources) >= 4
        for name, source in free_proxy_sources.items():
            assert "url" in source
            assert "format" in source
            assert "parser" in source

    def test_plain_parser(self):
        """Plain format parser should extract IP:PORT."""
        scraper = ProxyScraper()
        text = "192.168.1.1:8080\n10.0.0.1:3128\n"
        proxies = scraper._parse_plain(text, "test")
        assert len(proxies) == 2
        assert proxies[0].ip == "192.168.1.1"
        assert proxies[0].port == 8080
        assert proxies[1].ip == "10.0.0.1"
        assert proxies[1].port == 3128

    def test_plain_parser_with_protocol(self):
        """Parser should handle protocol prefix."""
        scraper = ProxyScraper()
        text = "https://192.168.1.1:8080\nsocks5://10.0.0.1:3128\n"
        proxies = scraper._parse_plain(text, "test")
        assert proxies[0].protocol == "https"
        assert proxies[1].protocol == "socks5"
        assert len(proxies) == 2

    def test_plain_parser_skips_comments(self):
        """Parser should skip comment lines."""
        scraper = ProxyScraper()
        text = "# Comment\n192.168.1.1:8080\n# Another comment\n"
        proxies = scraper._parse_plain(text, "test")
        assert len(proxies) == 1

    def test_plain_parser_skips_invalid(self):
        """Parser should skip invalid lines."""
        scraper = ProxyScraper()
        text = "not-an-ip\n192.168.1.1:8080\ninvalid:port\n"
        proxies = scraper._parse_plain(text, "test")
        assert len(proxies) == 1

    def test_geonode_parser(self):
        """Geonode JSON parser should extract proxy data."""
        scraper = ProxyScraper()
        import json
        text = json.dumps({
            "data": [
                {"ip": "1.2.3.4", "port": 8080, "protocols": ["http"], "country": "US", "speed": "fast"},
                {"ip": "5.6.7.8", "port": 3128, "protocols": ["https"], "country": "DE"},
            ]
        })
        proxies = scraper._parse_geonode(text, "test")
        assert len(proxies) == 2
        assert proxies[0].ip == "1.2.3.4"
        assert proxies[0].port == 8080
        assert proxies[0].country == "US"
        assert proxies[1].ip == "5.6.7.8"
        assert proxies[1].port == 3128
