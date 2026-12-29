import json
from logging.handlers import RotatingFileHandler

import pytest

from cad_mcp.core.runtime import (
    LOG_BACKUP_COUNT,
    LOG_MAX_BYTES,
    failure_json,
    get_logger,
    get_recent_error_id,
    setup_logging,
    success_json,
)


def test_success_response_keeps_existing_payload_shape(tmp_path):
    setup_logging(tmp_path)
    payload = {"ok": True, "mode": "dxf", "value": 3}

    assert json.loads(success_json(payload)) == payload


def test_success_response_rejects_non_finite_output():
    with pytest.raises(ValueError):
        success_json({"ok": True, "value": float("nan")})


def test_failure_response_is_structured_and_traceable(tmp_path):
    setup_logging(tmp_path)

    response = json.loads(failure_json(ValueError("bad radius"), "cad_draw_circle"))

    assert response["ok"] is False
    assert response["error"] == "bad radius"
    assert response["error_detail"]["code"] == "INVALID_ARGUMENT"
    assert response["error_detail"]["operation"] == "cad_draw_circle"
    assert response["error_detail"]["retryable"] is False
    assert response["error_detail"]["request_id"].startswith("cad-")
    assert get_recent_error_id() == response["error_detail"]["request_id"]


def test_timeout_error_is_marked_retryable(tmp_path):
    setup_logging(tmp_path)

    response = json.loads(failure_json(TimeoutError("timed out"), "cad_save_drawing"))

    assert response["error_detail"]["code"] == "BACKEND_BUSY"
    assert response["error_detail"]["retryable"] is True


def test_tool_failure_uses_structured_runtime_response():
    from cad_mcp.server import DrawLineInput, cad_draw_line

    response = json.loads(
        cad_draw_line(DrawLineInput(x1=0, y1=0, x2=10, y2=10))
    )

    assert response["ok"] is False
    assert response["error_detail"]["code"] == "PRECONDITION_FAILED"
    assert response["error_detail"]["operation"] == "cad_draw_line"


def test_rotating_log_limits_are_bounded(tmp_path):
    setup_logging(tmp_path)
    handlers = [
        handler
        for handler in get_logger().handlers
        if isinstance(handler, RotatingFileHandler)
    ]

    assert handlers
    assert handlers[0].maxBytes == LOG_MAX_BYTES
    assert handlers[0].backupCount == LOG_BACKUP_COUNT


def test_aud064_validation_payload():
    import pytest
    from pydantic import ValidationError
    from cad_mcp import server

    with pytest.raises(ValidationError) as error:
        server.SwitchModeInput(mode="sentinel_xyz")
    response = failure_json(error.value, "cad_switch_mode")
    assert "sentinel_xyz" not in response
    detail = json.loads(response)["error_detail"]
    assert detail["request_id"] and detail["details"]["validation_errors"][0]["loc"] == ["mode"]


def test_aud063_two_rotating_writers(tmp_path):
    import os
    import subprocess
    import sys

    code = """
from cad_mcp.core import runtime
import sys
runtime.LOG_MAX_BYTES=512
logger=runtime.setup_logging(role=sys.argv[1])
for i in range(50):
    logger.warning('x'*100)
logger.warning('last-'+sys.argv[1])
"""
    for _ in range(2):
        writers = [
            subprocess.Popen(
                [sys.executable, "-c", code, role],
                stderr=subprocess.PIPE,
                env=dict(os.environ, CAD_LOG_DIR=str(tmp_path)),
            )
            for role in ("server", "worker")
        ]
        for writer in writers:
            _, errors = writer.communicate(timeout=20)
            assert writer.returncode == 0 and b"Logging error" not in errors
    files = list(tmp_path.glob("*.log*"))
    assert len(files) <= 6
    text = "".join(p.read_text(encoding="utf8") for p in files)
    assert "last-server" in text and "last-worker" in text
