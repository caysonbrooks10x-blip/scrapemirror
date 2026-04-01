"""CAPTCHA solving infrastructure — 2Captcha, Anti-Captcha, CapMonster."""
from .solver import CaptchaSolver, CaptchaType, SolverConfig, SolverProvider, CircuitBreaker
from .detector import CaptchaDetector, CaptchaChallenge
from .injector import TokenInjector

__all__ = [
    "CaptchaSolver", "CaptchaType", "SolverConfig", "SolverProvider", "CircuitBreaker",
    "CaptchaDetector", "CaptchaChallenge", "TokenInjector",
]
