import json
from pathlib import Path

import pytest

from cad_mcp.config import ConfigError, load_config, load_settings, save_config


@pytest.mark.parametrize("mode", ["acad", "dxf"])
def test_file_configuration_is_loaded(tmp_path, mode):
    path = tmp_path / "config.json"
    save_config(
        {
            "drawings_dir": str(tmp_path / "drawings"),
            "log_dir": str(tmp_path / "logs"),
            "mode": mode,
        },
        path,
    )

    settings = load_settings(env={}, path=path)

    assert settings.drawings_dir == tmp_path / "drawings"
    assert settings.log_dir == tmp_path / "logs"
    assert settings.mode == mode


def test_missing_configuration_defaults_to_acad(tmp_path):
    path = tmp_path / "missing-config.json"

    settings = load_settings(env={}, path=path)

    assert settings.mode == "acad"
    assert not path.exists()


def test_environment_overrides_file_configuration(tmp_path):
    path = tmp_path / "config.json"
    save_config({"mode": "acad"}, path)

    settings = load_settings(env={"CAD_MODE": "dxf"}, path=path)

    assert settings.mode == "dxf"


def test_invalid_or_unknown_fields_are_rejected(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"unknown": "value"}', encoding="utf-8")

    with pytest.raises(ConfigError, match="未知字段"):
        load_config(path)


def test_config_is_written_as_utf8_json(tmp_path):
    path = tmp_path / "config.json"

    save_config({"drawings_dir": str(tmp_path / "中文图纸")}, path)

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["drawings_dir"].endswith("中文图纸")


@pytest.mark.parametrize("value", [None, 0, False, "", "  "])
def test_aud071_096_strict_payload(tmp_path, value):
    import jsonschema

    schema = json.loads(
        (Path(__file__).parents[2] / "config/cad-mcp.config.schema.json").read_text(encoding="utf8")
    )
    p = tmp_path / "settings.json"
    for key in ("drawings_dir", "log_dir"):
        with pytest.raises(ConfigError):
            save_config({key: value}, p)
        assert not p.exists()
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({key: value}, schema)
        jsonschema.validate({key: "中文 路径"}, schema)


def test_aud066_utf8_size(tmp_path):
    p = tmp_path / "settings.json"
    data = {"log_dir": "中"}
    size = len((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    data["log_dir"] += "a" * (65536 - size)
    save_config(data, p)
    assert p.stat().st_size == 65536 and load_config(p) == data
    with pytest.raises(ConfigError):
        save_config({"log_dir": data["log_dir"] + "x"}, p)
    assert load_config(p) == data


def test_aud067_parallel_save(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    p = tmp_path / "settings.json"
    barrier = Barrier(2)
    from cad_mcp import config

    replace = config._publish
    paths = []

    def interleave(self, target):
        paths.append(self)
        barrier.wait(5)
        return replace(self, target)

    monkeypatch.setattr(config, "_publish", interleave)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda v: save_config({"mode": v}, p), ["acad", "dxf"]))
    assert len(set(paths)) == 2 and load_config(p)["mode"] in {"acad", "dxf"}


def test_aud068_parallel_settings(tmp_path):
    import os
    import subprocess
    import sys

    path = tmp_path / "config.json"
    children = [
        subprocess.Popen(
            [sys.executable, "-m", "cad_mcp", "config", "set", key, value],
            env=dict(os.environ, CAD_CONFIG_FILE=str(path)),
        )
        for key, value in [("mode", "dxf"), ("log-dir", "A B"), ("drawings-dir", "中文 路径")]
    ]
    assert [c.wait(timeout=20) for c in children] == [0] * 3
    assert load_config(path) == {"mode": "dxf", "log_dir": "A B", "drawings_dir": "中文 路径"}


@pytest.mark.parametrize("key", ["CAD_DRAWINGS_DIR", "CAD_LOG_DIR"])
@pytest.mark.parametrize("value", ["", " ", " \t "])
def test_aud070_blank_environment(tmp_path, monkeypatch, key, value):
    from cad_mcp.core import runtime
    import logging

    monkeypatch.chdir(tmp_path)
    path = tmp_path / "config.json"
    save_config(dict(drawings_dir="stored", log_dir="stored"), path)
    with pytest.raises(ConfigError, match=key):
        load_settings(path=path, env={key: value})
    field = "log_dir" if key == "CAD_LOG_DIR" else "drawings_dir"
    assert getattr(load_settings(path=path, env={}), field) == Path("stored")
    assert getattr(load_settings(path=path, env={key: "A B"}), field) == Path("A B")
    if key == "CAD_LOG_DIR":
        logger = logging.Logger("audit")
        monkeypatch.setattr(runtime, "_LOGGER", logger)
        monkeypatch.setenv(key, value)
        with pytest.raises(ConfigError, match=key):
            runtime.setup_logging(log_dir=tmp_path / "valid")
        assert not logger.handlers
    assert list(tmp_path.iterdir()) == [path]
