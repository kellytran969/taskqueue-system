import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Optional

PRIORITIES = {"high": 3, "normal": 2, "low": 1}
JOB_TYPES = ["send_email", "generate_report", "resize_image", "fail_always"]
STATUSES = ["pending", "running", "completed", "failed", "dead", "cancelled"]


@dataclass
class Job:
    type: str
    payload: dict = field(default_factory=dict)
    priority: str = "normal"
    idempotency_key: Optional[str] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: str = "pending"
    attempts: int = 0
    max_attempts: int = 3
    result: Optional[dict] = None
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Job":
        allowed = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in allowed})

    def touch(self):
        self.updated_at = time.time()
