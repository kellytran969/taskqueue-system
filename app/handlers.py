"""Simulated job handlers. No real email, report, or image work happens here."""
import hashlib


def send_email(payload: dict) -> dict:
    to = payload.get("to", "user@example.com")
    subject = payload.get("subject", "(no subject)")
    return {"simulated": True, "sent_to": to, "subject": subject, "status": "sent"}


def generate_report(payload: dict) -> dict:
    name = payload.get("name", "report")
    rows = int(payload.get("rows", 100))
    digest = hashlib.sha256(f"{name}:{rows}".encode()).hexdigest()[:12]
    return {"simulated": True, "report": name, "rows": rows, "checksum": digest}


def resize_image(payload: dict) -> dict:
    source = payload.get("source", "image.png")
    width = int(payload.get("width", 800))
    height = int(payload.get("height", 600))
    return {"simulated": True, "source": source, "width": width, "height": height}


def fail_always(payload: dict) -> dict:
    raise RuntimeError("Simulated failure: fail_always always fails (DLQ demo)")


HANDLERS = {
    "send_email": send_email,
    "generate_report": generate_report,
    "resize_image": resize_image,
    "fail_always": fail_always,
}
