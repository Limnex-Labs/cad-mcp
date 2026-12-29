"""Per-user configuration with environment-variable overrides."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager
from collections.abc import Iterator
import threading
import tempfile
import time
import sys
import json
import os
from pathlib import Path
from typing import Mapping, Optional


_PUBLISH_LOCK = threading.Lock()
MAX_CONFIG_BYTES = 64 * 1024
CONFIG_FIELDS = {"drawings_dir", "log_dir", "mode", "semantic_policy"}
ENV_FIELDS = {
    "drawings_dir": "CAD_DRAWINGS_DIR",
    "log_dir": "CAD_LOG_DIR",
    "mode": "CAD_MODE",
    "semantic_policy": "CAD_SEMANTIC_POLICY",
}


class ConfigError(ValueError):
    """Raised when the user configuration cannot be safely loaded."""


@dataclass(frozen=True)
class Settings:
    drawings_dir: Path
    log_dir: Path
    mode: str
    config_path: Path
    semantic_policy: str = "strict"

    def as_dict(self) -> dict[str, str]:
        return {
            "drawings_dir": str(self.drawings_dir),
            "log_dir": str(self.log_dir),
            "mode": self.mode,
            "semantic_policy": self.semantic_policy,
            "config_path": str(self.config_path),
        }


def config_path(env: Optional[Mapping[str, str]] = None) -> Path:
    values = os.environ if env is None else env
    configured = values.get("CAD_CONFIG_FILE")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".cad-mcp" / "config.json"


def load_config(
    path: Optional[Path] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, str]:
    target = Path(path) if path is not None else config_path(env)
    try:
        size = target.stat().st_size
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ConfigError(f"无法检查配置文件 {target}: {exc}") from exc
    if size > MAX_CONFIG_BYTES:
        raise ConfigError(f"配置文件超过 {MAX_CONFIG_BYTES} 字节上限: {target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"无法读取配置文件 {target}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ConfigError("配置文件根节点必须是 JSON 对象")
    unknown = sorted(set(payload) - CONFIG_FIELDS)
    if unknown:
        raise ConfigError("配置文件包含未知字段: " + ", ".join(unknown))
    return load_config_payload(payload)


def directory_override(env: Mapping[str, str], key: str) -> str | None:
    """读取目录环境覆盖，保留合法值的原始空格。

    Args:
        env: 当前环境映射。
        key: 目录变量名。
    Returns:
        未设置时返回 None，已设置时返回原始值。
    Raises:
        ConfigError: 显式覆盖为空白。
    """
    if key not in env:
        return None
    if not env[key].strip():
        raise ConfigError(f"{key} 不允许为空白")
    return env[key]


def load_settings(
    *,
    env: Optional[Mapping[str, str]] = None,
    path: Optional[Path] = None,
) -> Settings:
    values = os.environ if env is None else env
    target = Path(path) if path is not None else config_path(values)
    drawings_override = directory_override(values, "CAD_DRAWINGS_DIR")
    logs_override = directory_override(values, "CAD_LOG_DIR")
    stored = load_config(target, env=values)
    drawings = drawings_override or stored.get("drawings_dir", str(Path.home() / "CAD"))
    logs = logs_override or stored.get("log_dir", str(Path.home() / ".cad-mcp" / "logs"))
    mode = values.get(ENV_FIELDS["mode"], stored.get("mode", "acad"))
    if mode not in {"dxf", "acad"}:
        raise ConfigError("CAD_MODE 只能是 dxf 或 acad")
    semantic_policy = values.get(ENV_FIELDS["semantic_policy"], stored.get("semantic_policy", "strict"))
    if semantic_policy not in {"strict", "legacy"}:
        raise ConfigError("CAD_SEMANTIC_POLICY 只能是 strict 或 legacy")
    return Settings(
        drawings_dir=Path(drawings).expanduser(),
        log_dir=Path(logs).expanduser(),
        mode=mode,
        config_path=target,
        semantic_policy=semantic_policy,
    )


def _publish(temporary: Path, target: Path) -> None:
    # Windows 上两个线程同时替换同一文件会触发共享冲突。
    with _PUBLISH_LOCK:
        temporary.replace(target)


def save_config(values: Mapping[str, str], path: Optional[Path] = None) -> Path:
    target = Path(path) if path is not None else config_path()
    validated = load_config_payload(values)
    encoded = (json.dumps(validated, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(encoded) > MAX_CONFIG_BYTES:
        raise ConfigError(f"配置文件超过 {MAX_CONFIG_BYTES} 字节上限")
    temporary = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, mode="wb", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(encoded)
        _publish(temporary, target)
    except OSError as exc:
        error = ConfigError(f"保存配置失败 {target}: {exc}")
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as cleanup:
                error.add_note(f"临时配置未清理: {cleanup}")
        raise error from exc
    return target


def load_config_payload(values: Mapping[str, str]) -> dict[str, str]:
    unknown = sorted(set(values) - CONFIG_FIELDS)
    if unknown:
        raise ConfigError("配置包含未知字段: " + ", ".join(unknown))
    payload = dict(values)
    for key, value in payload.items():
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"配置字段 {key} 必须是非空字符串")
    if payload.get("mode") not in {None, "dxf", "acad"}:
        raise ConfigError("mode 只能是 dxf 或 acad")
    if payload.get("semantic_policy") not in {None, "strict", "legacy"}:
        raise ConfigError("semantic_policy 只能是 strict 或 legacy")
    return payload


@contextmanager
def _edit_lock(target: Path) -> Iterator[None]:
    # 原子替换会使目标文件的锁失效，故持有固定同目录锁文件至整个更新结束。
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.with_name(target.name + ".lock").open("a+b") as lock:
            deadline = time.monotonic() + 5
            while True:
                try:
                    if sys.platform == "win32":
                        import msvcrt
                        lock.seek(0)
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise ConfigError(f"配置更新冲突: {target}") from exc
                    time.sleep(0.02)
            yield
    except OSError as exc:
        raise ConfigError(f"无法锁定配置 {target}: {exc}") from exc


def set_config_value(key: str, value: str, path: Optional[Path] = None) -> Path:
    if key not in CONFIG_FIELDS:
        raise ConfigError(f"未知配置字段: {key}")
    target = Path(path) if path is not None else config_path()
    with _edit_lock(target):
        values = load_config(target)
        values[key] = value
        return save_config(values, target)


def unset_config_value(key: str, path: Optional[Path] = None) -> Path:
    if key not in CONFIG_FIELDS:
        raise ConfigError(f"未知配置字段: {key}")
    target = Path(path) if path is not None else config_path()
    with _edit_lock(target):
        values = load_config(target)
        values.pop(key, None)
        return save_config(values, target)
