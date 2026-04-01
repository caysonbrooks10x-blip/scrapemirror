"""Tests for webhook system."""
import pytest
import time
from scrapemirror_core.core.webhooks.webhook import (
    WebhookManager, Webhook, WebhookDelivery, WebhookEvent
)


class TestWebhookManager:
    def test_register(self):
        manager = WebhookManager()
        wh_id = manager.register(
            url="https://example.com/webhook",
            events=[WebhookEvent.SCRAPE_COMPLETED],
            secret="test-secret",
        )
        assert wh_id is not None
        webhooks = manager.list_webhooks()
        assert len(webhooks) == 1
        assert webhooks[0].url == "https://example.com/webhook"

    def test_unregister(self):
        manager = WebhookManager()
        wh_id = manager.register(
            url="https://example.com/webhook",
            events=[WebhookEvent.SCRAPE_COMPLETED],
        )
        assert manager.unregister(wh_id) is True
        assert len(manager.list_webhooks()) == 0

    def test_unregister_nonexistent(self):
        manager = WebhookManager()
        assert manager.unregister("nonexistent") is False

    def test_signature_generation(self):
        """HMAC-SHA256 signature should be consistent."""
        sig1 = WebhookManager._sign("test payload", "secret")
        sig2 = WebhookManager._sign("test payload", "secret")
        assert sig1 == sig2
        assert len(sig1) == 64  # SHA256 hex

    def test_signature_differs_with_different_secrets(self):
        sig1 = WebhookManager._sign("test payload", "secret1")
        sig2 = WebhookManager._sign("test payload", "secret2")
        assert sig1 != sig2

    def test_verify_signature(self):
        payload = '{"event": "test"}'
        secret = "my-secret"
        sig = WebhookManager._sign(payload, secret)
        assert WebhookManager.verify_signature(payload, sig, secret) is True
        assert WebhookManager.verify_signature(payload, sig + "x", secret) is False

    @pytest.mark.asyncio
    async def test_emit_no_listeners(self):
        """Emitting event with no listeners should not raise."""
        manager = WebhookManager()
        # Should not raise
        await manager.emit(WebhookEvent.SCRAPE_COMPLETED, {"url": "test.com"})
