"""In-memory local OCR for photographed work orders.

The engine is initialized lazily in a worker thread. No input image is written
to disk, and only the small models bundled with RapidOCR are used.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from io import BytesIO
import re
import threading

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener


register_heif_opener()
Image.MAX_IMAGE_PIXELS = 35_000_000
CODE_RE = re.compile(r"^C[0-9]{5}(?:0[1-9]|1[0-2])(?!000)[0-9]{3}$")
CORRECTIONS = str.maketrans({"O": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8"})
LABEL_RE = re.compile(r"合[約约][號号編编][碼码號号]|合[約约]編[號号]|CONTRACT\s*(?:NO|NUMBER)", re.I)
_engine = None
_engine_lock = threading.Lock()


@dataclass(frozen=True)
class Line:
    text: str
    score: float
    box: tuple[tuple[float, float], ...]

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        x = [point[0] for point in self.box]
        y = [point[1] for point in self.box]
        return min(x), min(y), max(x), max(y)


def normalize_code(text: str) -> tuple[str, bool] | None:
    """Normalize one complete candidate; never slice a code from a longer token."""
    compact = re.sub(r"\s+", "", text).upper()
    if len(compact) != 11 or compact[0] != "C" or not compact[1:].isalnum():
        return None
    corrected = "C" + compact[1:].translate(CORRECTIONS)
    if not CODE_RE.fullmatch(corrected):
        return None
    return corrected, corrected != compact


def _candidates(text: str) -> list[tuple[str, bool]]:
    raw = re.sub(r"\s+", "", text)
    tokens = [raw] if raw.isalnum() else re.split(r"[^A-Za-z0-9]+", text)
    return [value for token in tokens if token and (value := normalize_code(token))]


def _read_lines(image: np.ndarray) -> list[Line]:
    with _engine_lock:
        # ONNX sessions can run from a worker but one session is shared serially.
        from rapidocr import RapidOCR
        global _engine
        if _engine is None:
            _engine = RapidOCR(params={"Rec.lang_type": "chinese_cht"})
        result = _engine(image)
    if result.boxes is None:
        return []
    return [Line(str(text), float(score), tuple((float(x), float(y)) for x, y in box))
            for box, text, score in zip(result.boxes, result.txts, result.scores)]


def _image_data(image: Image.Image, width: int = 900) -> str:
    preview = image.copy()
    preview.thumbnail((width, width * 2))
    output = BytesIO()
    preview.save(output, format="JPEG", quality=78, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def _document_correct(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 55, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:8]:
        if cv2.contourArea(contour) < width * height * .18:
            break
        polygon = cv2.approxPolyDP(contour, .025 * cv2.arcLength(contour, True), True)
        if len(polygon) != 4:
            continue
        points = polygon.reshape(4, 2).astype("float32")
        sums, diffs = points.sum(axis=1), np.diff(points, axis=1).ravel()
        corners = np.array([points[np.argmin(sums)], points[np.argmin(diffs)],
                            points[np.argmax(sums)], points[np.argmax(diffs)]], dtype="float32")
        top, right, bottom, left = corners
        out_w = int(max(np.linalg.norm(right - top), np.linalg.norm(bottom - left)))
        out_h = int(max(np.linalg.norm(left - top), np.linalg.norm(bottom - right)))
        if out_w < 250 or out_h < 150:
            continue
        target = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], dtype="float32")
        return cv2.warpPerspective(image, cv2.getPerspectiveTransform(corners, target), (out_w, out_h))
    # A visible page boundary is not guaranteed. Use long table rules to
    # estimate a small camera tilt without relying on fixed pixel positions.
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80,
                            minLineLength=max(70, int(width * .24)), maxLineGap=30)
    if lines is not None:
        angles = []
        for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
            angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
            if abs(angle) <= 12:
                angles.append(angle)
        if angles:
            angle = float(np.median(angles))
            if abs(angle) >= .5:
                matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
                return cv2.warpAffine(image, matrix, (width, height), borderValue=(255, 255, 255))
    return image


def _balance_lighting(image: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(image, cv2.COLOR_RGB2LAB)
    light, a, b = cv2.split(lab)
    adjusted = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8)).apply(light)
    return cv2.cvtColor(cv2.merge((adjusted, a, b)), cv2.COLOR_LAB2RGB)


def _decode(data: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(data)) as opened:
            if opened.format not in {"JPEG", "PNG", "HEIF", "HEIC"}:
                raise ValueError("只接受 JPG、JPEG、PNG 或 HEIC 照片。")
            image = ImageOps.exif_transpose(opened)
            image.load()
            if image.width < 200 or image.height < 200:
                raise ValueError("照片解析度過低，請重新拍攝。")
            return image.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("影像格式無法讀取，請選擇 JPG、PNG 或 HEIC 照片。") from exc


def _find_roi(lines: list[Line], width: int, height: int) -> tuple[int, int, int, int] | None:
    for label in lines:
        if not LABEL_RE.search(re.sub(r"\s+", "", label.text)):
            continue
        lx1, ly1, lx2, ly2 = label.bounds
        line_height = max(ly2 - ly1, 12)
        right = [line for line in lines if line is not label and line.bounds[0] > lx2
                 and abs((line.bounds[1] + line.bounds[3] - ly1 - ly2) / 2) < line_height * 1.25]
        if right:
            selected = min(right, key=lambda line: line.bounds[0])
            x1, y1, x2, y2 = selected.bounds
            pad_x, pad_y = max(12, int(line_height * .5)), max(8, int(line_height * .5))
            return max(0, int(x1 - pad_x)), max(0, int(y1 - pad_y)), min(width, int(x2 + pad_x)), min(height, int(y2 + pad_y))
        # The value may be illegible in the first pass. Use the same-row cell region.
        x1 = int(min(width - 1, lx2 + line_height * .25))
        return x1, max(0, int(ly1 - line_height)), width, min(height, int(ly2 + line_height))
    return None


def _choose(lines: list[Line]) -> list[dict]:
    found: dict[str, dict] = {}
    for line in lines:
        for code, corrected in _candidates(line.text):
            current = found.get(code)
            entry = {"code": code, "score": round(line.score, 3), "corrected": corrected}
            if current is None or current["score"] < entry["score"]:
                found[code] = entry
    return sorted(found.values(), key=lambda item: item["score"], reverse=True)


def recognize_photo(data: bytes, name: str) -> dict:
    image = _decode(data)
    original_preview = _image_data(image)
    image.thumbnail((2400, 2400))
    corrected = _document_correct(np.asarray(image))
    best: tuple[list[Line], np.ndarray, float] | None = None
    for turn in range(4):
        rotated = np.rot90(corrected, turn).copy()
        rotated = _balance_lighting(rotated)
        bright = ImageEnhance.Contrast(Image.fromarray(rotated)).enhance(1.35)
        lines = _read_lines(np.asarray(bright))
        quality = sum(line.score for line in lines if LABEL_RE.search(line.text)) * 3 + sum(
            line.score for line in lines if _candidates(line.text))
        if best is None or quality > best[2]:
            best = lines, rotated, quality
        if quality >= 3.5:
            break
    assert best is not None
    lines, oriented, _ = best
    height, width = oriented.shape[:2]
    roi_rect = _find_roi(lines, width, height)
    roi_preview = None
    roi_candidates: list[dict] = []
    if roi_rect:
        x1, y1, x2, y2 = roi_rect
        roi = oriented[y1:y2, x1:x2]
        if roi.size:
            roi_image = Image.fromarray(roi)
            roi_preview = _image_data(roi_image, 700)
            roi_candidates = _choose(_read_lines(np.asarray(ImageEnhance.Contrast(roi_image).enhance(1.6))))
    candidates = roi_candidates or _choose(lines)
    status = "complete" if len(candidates) == 1 and candidates[0]["score"] >= .72 else "needs_review"
    if not candidates:
        message = "未找到符合格式的合約號碼，請重新拍攝或手動修正。"
    elif len(candidates) > 1:
        message = "辨識到多組候選號碼，請確認正確的一組。"
    elif candidates[0]["corrected"]:
        message = "號碼含 OCR 自動校正，請核對照片後確認。"
    elif status == "needs_review":
        message = "辨識信心不足，請核對照片後確認。"
    else:
        message = "辨識完成，請核對照片後確認帶入。"
    return {"name": name, "status": status, "message": message, "candidates": candidates,
            "selected_code": candidates[0]["code"] if len(candidates) == 1 else "",
            "original_preview": original_preview, "roi_preview": roi_preview}
