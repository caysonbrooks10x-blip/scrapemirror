"""Webhook system — trigger scrapes and send results to external services."""
from .webhook import Webhook, WebhookDelivery, WebhookEvent, WebhookManager

__all__ = ["Webhook", "WebhookDelivery", "WebhookEvent", "WebhookManager"]
