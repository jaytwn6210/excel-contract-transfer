"""Photo OCR and LAN receiver acceptance checks using generated work orders."""

from io import BytesIO
import http.client
import json
from pathlib import Path
import re
import socket
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from contract_ocr import Line, _choose, _document_correct, _find_roi, normalize_code, recognize_photo
from mobile_capture import CaptureService, _mobile_html


def work_order(code: str) -> bytes:
    image = Image.new("RGB", (1500, 820), "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("C:/Windows/Fonts/msjh.ttc")
    font = ImageFont.truetype(str(font_path), 46) if font_path.is_file() else ImageFont.load_default()
    draw.rectangle((50, 90, 1450, 690), outline="black", width=3)
    draw.line((50, 250, 1450, 250), fill="black", width=2)
    draw.line((540, 90, 540, 690), fill="black", width=2)
    draw.text((95, 160), "合約號碼", font=font, fill="black")
    draw.text((590, 160), code, font=font, fill="black")
    output = BytesIO()
    image.save(output, "PNG")
    return output.getvalue()


class OcrTest(unittest.TestCase):
    def test_complete_code_validation_and_correction(self):
        self.assertEqual(normalize_code("c001 26 12 001"), ("C0012612001", False))
        self.assertEqual(normalize_code("C0O1261200I"), ("C0012612001", True))
        for invalid in ("AC0012612001", "C0012613001", "C0012612000", "C00126120011"):
            self.assertIsNone(normalize_code(invalid))

    def test_roi_uses_label_and_right_hand_box_geometry(self):
        label = Line("合約號碼／合約編號", .99, ((20, 30), (200, 30), (200, 70), (20, 70)))
        value = Line("C0012612001", .99, ((280, 32), (480, 32), (480, 68), (280, 68)))
        self.assertEqual(_find_roi([label, value], 1000, 500), (260, 12, 500, 88))

    def test_deskew_accepts_opencv_flat_line_shape(self):
        image = np.full((300, 500, 3), 255, dtype=np.uint8)
        with patch("contract_ocr.cv2.findContours", return_value=([], None)), patch(
            "contract_ocr.cv2.HoughLinesP", return_value=np.array([[10, 10, 300, 12]], dtype=np.int32)
        ):
            self.assertEqual(_document_correct(image).shape, image.shape)

    def test_local_ocr_recognizes_generated_work_order(self):
        result = recognize_photo(work_order("C0012612001"), "sample.png")
        self.assertIn("C0012612001", [item["code"] for item in result["candidates"]], result)
        self.assertTrue(result["original_preview"].startswith("data:image/jpeg;base64,"))
        self.assertTrue(result["roi_preview"].startswith("data:image/jpeg;base64,"))

    def test_invalid_image_returns_clear_error(self):
        with self.assertRaisesRegex(ValueError, "影像格式"):
            recognize_photo(b"not an image", "bad.jpg")

    def test_heic_photo_decodes_locally(self):
        from pillow_heif import register_heif_opener
        register_heif_opener()
        source = Image.open(BytesIO(work_order("C0202612007")))
        output = BytesIO()
        source.save(output, format="HEIF")
        result = recognize_photo(output.getvalue(), "iphone.heic")
        self.assertIn("C0202612007", [item["code"] for item in result["candidates"]], result)

    def test_rotated_and_tilted_photos(self):
        source = Image.open(BytesIO(work_order("C0012612001")))
        for image in (source.transpose(Image.Transpose.ROTATE_90), source.rotate(7, expand=True, fillcolor="white")):
            output = BytesIO()
            image.save(output, format="JPEG", quality=90)
            result = recognize_photo(output.getvalue(), "angled.jpg")
            self.assertIn("C0012612001", [item["code"] for item in result["candidates"]], result)

    def test_multiple_candidates_require_review(self):
        box = ((0, 0), (100, 0), (100, 30), (0, 30))
        choices = _choose([Line("C0012612001", .95, box), Line("C0202612007", .91, box)])
        self.assertEqual([item["code"] for item in choices], ["C0012612001", "C0202612007"])


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.seen = []
        def recognizer(data, name):
            self.seen.append((len(data), name))
            return {"name": name, "status": "complete", "message": "ok", "candidates": [{"code": "C0012612001", "score": .99, "corrected": False}], "selected_code": "C0012612001", "original_preview": None, "roi_preview": None}
        self.service = CaptureService(recognizer, lambda: "127.0.0.1")
        self.addCleanup(self.service.stop)

    def _request(self, method: str, url: str, body: bytes = b"", kind: str = "image/png"):
        parsed = urlsplit(url)
        connection = http.client.HTTPConnection("127.0.0.1", parsed.port, timeout=5)
        connection.request(method, parsed.path + ("?" + parsed.query if parsed.query else ""), body,
                           {"Content-Type": kind, "Content-Length": str(len(body))})
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_two_photos_in_order_token_rotation_and_close(self):
        started = self.service.start()
        self.assertGreaterEqual(started["expires_in"], 598)
        self.assertLessEqual(started["expires_in"], 600)
        self.assertTrue(started["qr_data_url"].startswith("data:image/png;base64,"))
        self.assertIn(b"multiple", _mobile_html("token"))
        self.assertIn(b"capture=", _mobile_html("token"))
        self.assertEqual(self._request("GET", started["url"])[0], 200)
        self.assertEqual(self.service.status()["state"], "waiting_upload")
        for number in (1, 2):
            url = started["url"].replace("/t/", "/upload/") + f"?name=photo{number}.png"
            self.assertEqual(self._request("POST", url, work_order("C0012612001"))[0], 202)
        for _ in range(100):
            if self.service.status()["processed"] == 2:
                break
            time.sleep(.02)
        self.assertEqual([row["index"] for row in self.service.status()["results"]], [1, 2])
        refreshed = self.service.refresh()
        self.assertNotEqual(refreshed["url"], started["url"])
        self.assertGreaterEqual(refreshed["expires_in"], 598)
        self.assertLessEqual(refreshed["expires_in"], 600)
        self.assertEqual(self._request("GET", started["url"])[0], 410)
        self.service.stop()
        self.assertEqual(self.service.status()["results"], [])
        self.assertEqual(self.service.status()["state"], "closed")

    def test_rejects_invalid_format_size_and_expired_token(self):
        started = self.service.start()
        upload = started["url"].replace("/t/", "/upload/")
        self.assertEqual(self._request("POST", upload, b"oops", "text/plain")[0], 415)
        self.assertEqual(self._request("POST", upload, b"oops", "image/png")[0], 415)
        with self.service._lock:
            self.service._expires = time.monotonic() - 1
        self.assertEqual(self._request("GET", started["url"])[0], 410)
        self.assertEqual(self._request("POST", upload, b"data", "image/png")[0], 410)

    def test_interrupted_upload_keeps_no_photo(self):
        started = self.service.start()
        parsed = urlsplit(started["url"].replace("/t/", "/upload/"))
        with socket.create_connection(("127.0.0.1", parsed.port), timeout=5) as connection:
            connection.sendall((f"POST {parsed.path} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                                "Content-Type: image/png\r\nContent-Length: 10000\r\n\r\n").encode() + b"partial")
            connection.shutdown(socket.SHUT_WR)
        for _ in range(100):
            if self.service.status()["received"] == 0:
                break
            time.sleep(.02)
        self.assertEqual(self.service.status()["received"], 0)
        self.assertEqual(self.service.status()["results"], [])


if __name__ == "__main__":
    unittest.main()
