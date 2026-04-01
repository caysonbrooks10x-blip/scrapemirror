"""Local CAPTCHA solver — free alternatives to 2Captcha."""
from .image_solver import ImageCaptchaSolver
from .turnstile_bypass import TurnstileBypass

__all__ = ["ImageCaptchaSolver", "TurnstileBypass"]
