import cv2
import numpy as np


def decode_qrcode_image(image_bytes: bytes) -> str:
    """Decode a QR Code string from raw image bytes using OpenCV."""
    if not image_bytes:
        raise ValueError("Empty image file.")

    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Invalid or unsupported image format.")

    detector = cv2.QRCodeDetector()
    decoded_text, _points, _ = detector.detectAndDecode(image)
    if decoded_text and decoded_text.strip():
        return decoded_text.strip()

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    decoded_text, _points, _ = detector.detectAndDecode(gray)
    if decoded_text and decoded_text.strip():
        return decoded_text.strip()

    raise ValueError("No QR Code detected in the provided image.")
