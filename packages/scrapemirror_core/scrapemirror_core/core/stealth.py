"""Stealth configuration for fingerprint randomization."""
from dataclasses import dataclass
from typing import Optional
import random


@dataclass
class StealthConfig:
    """Stealth fingerprint configuration for browser automation."""
    rotate_user_agent: bool = True
    randomize_viewport: bool = True
    use_stealth_js: bool = True
    fake_webgl: bool = True
    fake_canvas: bool = True
    remove_webdriver_property: bool = True
    session_persistence: bool = False
    block_js_navigator: bool = False

    USER_AGENTS = [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    ]

    VIEWPORTS = [
        (1920, 1080),
        (1366, 768),
        (1440, 900),
        (1536, 864),
        (1280, 720),
        (2560, 1440),
        (3840, 2160),
    ]

    def random_user_agent(self) -> str:
        if self.rotate_user_agent:
            return random.choice(self.USER_AGENTS)
        return self.USER_AGENTS[0]

    def random_viewport(self) -> tuple[int, int]:
        if self.randomize_viewport:
            return random.choice(self.VIEWPORTS)
        return self.VIEWPORTS[0]

    def stealth_script(self) -> str:
        """Generate JavaScript for stealth injection."""
        scripts = []
        if self.remove_webdriver_property:
            scripts.append("Object.defineProperty(navigator, 'webdriver', {get: () => false});")
        if self.fake_webgl:
            scripts.append("""
                const getParameter = WebGLRenderingContext.prototype.getParameter;
                WebGLRenderingContext.prototype.getParameter = function(param) {
                    if (param === 37445) return 'Intel Inc.';
                    if (param === 37446) return 'Intel Iris OpenGL Engine';
                    return getParameter.call(this, param);
                };
            """)
        if self.fake_canvas:
            scripts.append("""
                const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
                HTMLCanvasElement.prototype.toDataURL = function() {
                    return originalToDataURL.apply(this, arguments);
                };
            """)
        return "\n".join(scripts)
