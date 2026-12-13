"""Short-lived LAN photo receiver with in-memory OCR results."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import ipaddress
import json
import qrcode
import secrets
import socket
import threading
import time
from urllib.parse import unquote, urlsplit

from contract_ocr import recognize_photo


TOKEN_SECONDS = 600
MAX_PHOTOS = 10
MAX_PHOTO_BYTES = 12 * 1024 * 1024
MAX_TOTAL_BYTES = 60 * 1024 * 1024
ACCEPTED_TYPES = {"image/jpeg", "image/png", "image/heic", "image/heif"}


def _image_matches_type(data: bytes, kind: str) -> bool:
    if kind == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if kind == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    return len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in {
        b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"
    }


def local_address() -> str:
    candidates: list[str] = []
    try:
        for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = entry[4][0]
            if ipaddress.ip_address(address).is_private and not address.startswith("127."):
                candidates.append(address)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))  # Determines the route; no packet is sent.
            address = probe.getsockname()[0]
            if ipaddress.ip_address(address).is_private and not address.startswith("127."):
                candidates.insert(0, address)
    except OSError:
        pass
    if not candidates:
        raise RuntimeError("找不到可供手機連線的區域網路 IPv4 位址。請確認電腦與手機連接同一個網路。")
    return candidates[0]


def _mobile_html(token: str) -> bytes:
    # Token is URL-safe and only interpolated into an HTML attribute and JS string.
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>傳送合約照片</title><style>body{{margin:0;background:#0b1421;color:#e8f4f8;font:16px system-ui}}main{{max-width:540px;margin:auto;padding:28px 20px}}h1{{font-size:24px}}p{{color:#a8c1ce;line-height:1.6}}.card{{background:#172a3b;border:1px solid #355064;border-radius:16px;padding:22px;margin:20px 0}}label{{display:block;background:#55d7bc;color:#062420;text-align:center;padding:15px;border-radius:10px;font-weight:700;margin:12px 0}}input{{position:absolute;opacity:0;width:1px;height:1px}}#status{{white-space:pre-wrap}}small{{color:#86a7b8}}</style></head><body><main><h1>拍照辨識合約號碼</h1><p>選擇照片後，影像只傳送至同一區域網路的電腦並在本機辨識。每次最多 10 張，單張 12 MB。</p><div class="card"><label for="camera">📷 拍照</label><input id="camera" type="file" accept="image/jpeg,image/png,image/heic,image/heif" capture="environment"><label for="album">選取相簿照片（可多選）</label><input id="album" type="file" accept="image/jpeg,image/png,image/heic,image/heif" multiple><p id="status">等待照片上傳</p></div><small>請保持此頁面與電腦在同一個 Wi-Fi；辨識結果會顯示在電腦上，須由你確認後才帶入。</small></main><script>
const token={json.dumps(token)};let sent=0;
async function upload(files){{const status=document.getElementById('status');for(const file of files){{if(sent>=10){{status.textContent='最多只能上傳 10 張。';break}}if(file.size>12*1024*1024){{status.textContent=file.name+' 超過 12 MB，請縮小照片。';continue}}status.textContent='照片傳輸中：'+file.name;const ext=file.name.toLowerCase();const kind=['image/jpeg','image/png','image/heic','image/heif'].includes(file.type)?file.type:(ext.endsWith('.heic')?'image/heic':ext.endsWith('.heif')?'image/heif':ext.endsWith('.png')?'image/png':'image/jpeg');try{{const response=await fetch('/upload/'+token+'?name='+encodeURIComponent(file.name),{{method:'POST',headers:{{'Content-Type':kind}},body:file}});const body=await response.json();if(!response.ok){{status.textContent=body.error||'上傳失敗';break}}sent++;status.textContent='已傳送 '+sent+' 張；請到電腦確認辨識結果。'}}catch(error){{status.textContent='連線中斷。請確認手機與電腦在同一區域網路，並檢查 Windows 防火牆是否允許此程式連線。';break}}}}}}
document.getElementById('camera').addEventListener('change',e=>upload(e.target.files));document.getElementById('album').addEventListener('change',e=>upload(e.target.files));
</script></body></html>""".encode("utf-8")


class CaptureService:
    def __init__(self, recognizer=recognize_photo, address_provider=local_address):
        self._recognizer = recognizer
        self._address_provider = address_provider
        self._lock = threading.RLock()
        self._server: ThreadingHTTPServer | None = None
        self._token = ""
        self._expires = 0.0
        self._state = "closed"
        self._results: list[dict] = []
        self._count = 0
        self._processed = 0
        self._total_bytes = 0
        self._generation = 0
        self._url = ""

    def _valid(self, token: str) -> bool:
        return bool(self._token) and secrets.compare_digest(token, self._token) and time.monotonic() < self._expires

    def _response(self) -> dict:
        with self._lock:
            state = "expired" if self._state != "closed" and time.monotonic() >= self._expires else self._state
            return {"state": state, "url": self._url if state != "closed" else "",
                    "expires_in": max(0, int(self._expires - time.monotonic())),
                    "received": self._count, "processed": self._processed, "results": list(self._results),
                    "max_photos": MAX_PHOTOS}

    def status(self) -> dict:
        return self._response()

    def start(self) -> dict:
        self.stop()
        address = self._address_provider()
        service = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _send(self, status: int, data: bytes, content_type: str) -> None:
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.send_header("Referrer-Policy", "no-referrer")
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass  # The phone may have left Wi-Fi before receiving the reply.

            def _error(self, status: int, message: str) -> None:
                self._send(status, json.dumps({"error": message}, ensure_ascii=False).encode(), "application/json; charset=utf-8")

            def do_GET(self) -> None:
                path = urlsplit(self.path).path
                if not path.startswith("/t/"):
                    self._error(404, "找不到頁面。")
                    return
                token = path.removeprefix("/t/")
                with service._lock:
                    valid = service._valid(token)
                    if valid:
                        service._state = "waiting_upload"
                if not valid:
                    self._error(410, "QR Code 已過期，請回電腦重新產生。")
                    return
                self._send(200, _mobile_html(token), "text/html; charset=utf-8")

            def do_POST(self) -> None:
                parsed = urlsplit(self.path)
                if not parsed.path.startswith("/upload/"):
                    self._error(404, "找不到上傳位置。")
                    return
                token = parsed.path.removeprefix("/upload/")
                length = self.headers.get("Content-Length", "")
                kind = self.headers.get("Content-Type", "").split(";", 1)[0].lower()
                if not length.isdigit() or not 0 < int(length) <= MAX_PHOTO_BYTES:
                    self._error(413, "照片超過 12 MB 或大小無效。")
                    return
                if kind not in ACCEPTED_TYPES:
                    self._error(415, "只接受 JPG、PNG 或 HEIC 照片。")
                    return
                with service._lock:
                    if not service._valid(token):
                        self._error(410, "QR Code 已過期，請回電腦重新產生。")
                        return
                    if service._count >= MAX_PHOTOS or service._total_bytes + int(length) > MAX_TOTAL_BYTES:
                        self._error(413, "本次照片數量或總容量已達上限。")
                        return
                    service._count += 1
                    service._total_bytes += int(length)
                    number = service._count
                    generation = service._generation
                    service._state = "uploading"
                try:
                    self.connection.settimeout(30)
                    data = self.rfile.read(int(length))
                    if len(data) != int(length):
                        raise ConnectionError("照片傳輸中斷。")
                except (OSError, ConnectionError):
                    with service._lock:
                        if generation == service._generation:
                            service._count -= 1
                            service._total_bytes -= int(length)
                            service._state = "waiting_upload"
                    self._error(400, "照片傳輸中斷，請重新上傳。")
                    return
                if not _image_matches_type(data, kind):
                    with service._lock:
                        if generation == service._generation:
                            service._count -= 1
                            service._total_bytes -= int(length)
                            service._state = "waiting_upload"
                    self._error(415, "照片內容與檔案格式不符。")
                    return
                name = unquote(parsed.query.removeprefix("name="))[:100] or f"照片 {number}"
                threading.Thread(target=service._process, args=(generation, number, data, name), daemon=True).start()
                self._send(202, b'{"accepted":true}', "application/json")

        server = ThreadingHTTPServer((address, 0), Handler)
        server.daemon_threads = True
        with self._lock:
            self._server = server
            self._token = secrets.token_urlsafe(32)
            self._expires = time.monotonic() + TOKEN_SECONDS
            self._state = "waiting_connection"
            self._url = f"http://{address}:{server.server_port}/t/{self._token}"
        threading.Thread(target=server.serve_forever, name="mobile-capture-http", daemon=True).start()
        return self._with_qr()

    def _with_qr(self) -> dict:
        output = BytesIO()
        qrcode.make(self._url, box_size=6, border=2).save(output, format="PNG")
        return {**self._response(), "qr_data_url": "data:image/png;base64," + __import__("base64").b64encode(output.getvalue()).decode("ascii")}

    def refresh(self) -> dict:
        with self._lock:
            if self._server is None:
                raise RuntimeError("照片接收服務尚未啟動。")
            self._token = secrets.token_urlsafe(32)
            self._expires = time.monotonic() + TOKEN_SECONDS
            self._url = self._url.rsplit("/", 1)[0] + "/" + self._token
            self._state = "waiting_connection"
            return self._with_qr()

    def reset_photos(self) -> dict:
        with self._lock:
            if self._server is None:
                raise RuntimeError("照片接收服務尚未啟動。")
            self._generation += 1
            self._results.clear()
            self._count = 0
            self._processed = 0
            self._total_bytes = 0
            self._state = "waiting_upload"
            return self._response()

    def _process(self, generation: int, number: int, data: bytes, name: str) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._state = "ocr"
        try:
            result = self._recognizer(data, name)
        except Exception as exc:
            result = {"name": name, "status": "error", "message": str(exc), "candidates": [],
                      "selected_code": "", "original_preview": None, "roi_preview": None}
        finally:
            data = b""
        with self._lock:
            if generation == self._generation:
                self._state = "validating"
                self._results.append({"index": number, **result})
                self._processed += 1
                self._results.sort(key=lambda item: item["index"])
                if self._processed < self._count:
                    self._state = "ocr"
                elif not any(item["candidates"] for item in self._results):
                    self._state = "failed"
                else:
                    self._state = "complete" if all(item["status"] == "complete" for item in self._results) else "needs_review"

    def stop(self) -> dict:
        with self._lock:
            server = self._server
            self._server = None
            self._generation += 1
            self._token = ""
            self._expires = 0
            self._url = ""
            self._state = "closed"
            self._results.clear()
            self._count = 0
            self._processed = 0
            self._total_bytes = 0
        if server:
            server.shutdown()
            server.server_close()
        return self._response()
