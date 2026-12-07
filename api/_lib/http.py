# api/_lib/http.py — shared request/response helpers for the API routes.
# Not a route itself (underscore-prefixed module inside api/_lib/).
import base64
import json
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler

MAX_RESUME_CHARS = 50_000
MAX_QUESTION_CHARS = 1_000
MAX_PDF_BYTES = 4 * 1024 * 1024  # 4 MB — Vercel request bodies cap at ~4.5 MB

VALID_STRATEGIES = ("zero_shot", "few_shot", "chain_of_thought")


def send_json(handler: BaseHTTPRequestHandler, status: int, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def send_error(handler: BaseHTTPRequestHandler, status: int, message: str) -> None:
    send_json(handler, status, {"error": message})


def read_body(handler: BaseHTTPRequestHandler) -> bytes:
    length = int(handler.headers.get("Content-Length") or 0)
    return handler.rfile.read(length) if length > 0 else b""


def read_json(handler: BaseHTTPRequestHandler) -> dict:
    body = read_body(handler)
    if not body:
        return {}
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def parse_multipart_pdf(handler: BaseHTTPRequestHandler, body: bytes):
    """Extract (pdf_bytes, fields) from a multipart/form-data body.

    Returns (pdf_bytes or None, fields dict). Uses only stdlib email.
    """
    content_type = handler.headers.get("Content-Type", "")
    msg = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body
    )
    pdf_bytes = None
    fields: dict[str, str] = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            disp = part.get("Content-Disposition", "")
            name = part.get_param("name", header="content-disposition")
            filename = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if filename:
                pdf_bytes = payload
            elif name:
                fields[name] = payload.decode("utf-8", "replace")
    return pdf_bytes, fields


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """Same extraction as the Streamlit app: PyMuPDF, join page text."""
    import fitz  # PyMuPDF

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        text = "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()
    return text.strip()


def validate_resume_text(text) -> str | None:
    """Return an error message if the resume text is invalid, else None."""
    if not isinstance(text, str) or not text.strip():
        return "No resume text provided."
    if len(text) > MAX_RESUME_CHARS:
        return f"Resume text is too long (max {MAX_RESUME_CHARS:,} characters)."
    return None


def decode_pdf_input(handler: BaseHTTPRequestHandler):
    """Accept a PDF as multipart upload, raw application/pdf body, or
    base64 JSON. Returns (pdf_bytes or None, error message or None)."""
    content_type = handler.headers.get("Content-Type", "")
    body = read_body(handler)
    if not body:
        return None, "No file uploaded."
    if len(body) > MAX_PDF_BYTES + 1024 * 1024:  # allow base64 overhead
        return None, "PDF is too large (max 4 MB)."
    if content_type.startswith("multipart/"):
        pdf_bytes, _fields = parse_multipart_pdf(handler, body)
        if pdf_bytes is None:
            return None, "No PDF file found in the upload."
        if len(pdf_bytes) > MAX_PDF_BYTES:
            return None, "PDF is too large (max 4 MB)."
        return pdf_bytes, None
    if content_type.startswith("application/pdf"):
        return body, None
    # JSON with base64-encoded PDF
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "Unsupported upload format."
    b64 = data.get("pdf_base64") if isinstance(data, dict) else None
    if not b64:
        return None, "No PDF file found in the upload."
    try:
        pdf_bytes = base64.b64decode(b64, validate=True)
    except Exception:
        return None, "Invalid base64 PDF data."
    if len(pdf_bytes) > MAX_PDF_BYTES:
        return None, "PDF is too large (max 4 MB)."
    return pdf_bytes, None
