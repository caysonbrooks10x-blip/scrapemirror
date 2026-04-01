"""Free local image CAPTCHA solver using Tesseract + OpenCV preprocessing."""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from typing import Optional

log = logging.getLogger(__name__)


@dataclass
class CaptchaSolveResult:
    success: bool
    text: Optional[str]
    confidence: float
    method: str
    error: Optional[str] = None


class ImageCaptchaSolver:
    """
    Free local image CAPTCHA solver.
    Uses Tesseract OCR with OpenCV preprocessing for better accuracy.
    No paid API needed.
    """

    def __init__(self, tesseract_cmd: Optional[str] = None):
        self.tesseract_cmd = tesseract_cmd
        self._tesseract_available = None
        self._opencv_available = None

    def _check_dependencies(self) -> tuple[bool, bool]:
        if self._tesseract_available is None:
            try:
                import subprocess
                result = subprocess.run(
                    ["tesseract", "--version"],
                    capture_output=True, timeout=5,
                )
                self._tesseract_available = result.returncode == 0
            except Exception:
                self._tesseract_available = False

        if self._opencv_available is None:
            try:
                import cv2
                self._opencv_available = True
            except ImportError:
                self._opencv_available = False

        return self._tesseract_available, self._opencv_available

    async def solve(self, image_bytes: bytes) -> CaptchaSolveResult:
        """
        Solve an image CAPTCHA from raw bytes.
        Returns the extracted text and confidence score.
        """
        tesseract_ok, opencv_ok = self._check_dependencies()

        if not tesseract_ok:
            return CaptchaSolveResult(
                success=False, text=None, confidence=0.0,
                method="none", error="Tesseract not installed",
            )

        import subprocess
        from PIL import Image

        # Preprocess image
        processed = image_bytes
        if opencv_ok:
            processed = self._preprocess_opencv(image_bytes)

        # Write to temp file for tesseract
        import tempfile
        import os

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            f.write(processed)
            tmp_path = f.name

        try:
            # Try multiple PSM modes
            best_result = ""
            best_conf = 0.0
            best_psm = 0

            psms = [7, 8, 6, 11, 12]  # Different page segmentation modes
            for psm in psms:
                try:
                    result = subprocess.run(
                        [
                            "tesseract", tmp_path, "stdout",
                            "--oem", "3", "--psm", str(psm),
                            "-c", "tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
                        ],
                        capture_output=True, timeout=10,
                    )
                    if result.returncode == 0:
                        text = result.stdout.decode().strip()
                        # Estimate confidence from output quality
                        conf = self._estimate_confidence(text)
                        if conf > best_conf:
                            best_result = text
                            best_conf = conf
                            best_psm = psm
                except Exception:
                    continue

            if best_result:
                log.info(f"captcha_solver: solved '{best_result}' (PSM={best_psm}, conf={best_conf:.2f})")
                return CaptchaSolveResult(
                    success=True,
                    text=best_result,
                    confidence=best_conf,
                    method=f"tesseract-psm-{best_psm}",
                )
            else:
                return CaptchaSolveResult(
                    success=False, text=None, confidence=0.0,
                    method="tesseract", error="No text extracted",
                )
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    def _preprocess_opencv(self, image_bytes: bytes) -> bytes:
        """Preprocess image with OpenCV for better OCR."""
        import cv2
        import numpy as np
        from PIL import Image

        # Convert bytes to numpy array
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_GRAYSCALE)

        if img is None:
            return image_bytes

        # Resize if too small
        h, w = img.shape
        if w < 200:
            img = cv2.resize(img, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)

        # Increase contrast
        img = cv2.convertScaleAbs(img, alpha=2.0, beta=0)

        # Denoise
        img = cv2.fastNlMeansDenoising(img, h=10)

        # Threshold
        _, img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Encode back to PNG
        _, buffer = cv2.imencode(".png", img)
        return buffer.tobytes()

    def _estimate_confidence(self, text: str) -> float:
        """Rough confidence estimate based on text quality."""
        if not text:
            return 0.0
        # Penalize very short/long outputs
        if len(text) < 3 or len(text) > 20:
            return 0.1
        # Reward alphanumeric
        if re.match(r'^[A-Za-z0-9]+$', text):
            return 0.8
        return 0.4

    async def solve_from_url(self, image_url: str) -> CaptchaSolveResult:
        """Download and solve a CAPTCHA from a URL."""
        import httpx
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(image_url)
                resp.raise_for_status()
                return await self.solve(resp.content)
        except Exception as e:
            return CaptchaSolveResult(
                success=False, text=None, confidence=0.0,
                method="download", error=str(e),
            )
