import json

from cad_mcp import cli


def test_config_set_and_show(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    drawings = tmp_path / "drawings"
    monkeypatch.setenv("CAD_CONFIG_FILE", str(path))
    monkeypatch.delenv("CAD_DRAWINGS_DIR", raising=False)

    assert cli.main(["config", "set", "drawings-dir", str(drawings)]) == 0
    assert cli.main(["config", "show"]) == 0

    output = capsys.readouterr().out
    start = output.index("{")
    settings = json.loads(output[start:])
    assert settings["drawings_dir"] == str(drawings)
    assert settings["config_path"] == str(path)


def test_config_unset_restores_default(tmp_path, monkeypatch, capsys):
    path = tmp_path / "config.json"
    monkeypatch.setenv("CAD_CONFIG_FILE", str(path))

    monkeypatch.delenv("CAD_MODE", raising=False)
    cli.main(["config", "set", "mode", "dxf"])
    cli.main(["config", "unset", "mode"])

    assert json.loads(path.read_text(encoding="utf-8")) == {}
    capsys.readouterr()
    assert cli.main(["config", "show"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "acad"


def test_aud065_module_exit_codes(monkeypatch, tmp_path):
    import subprocess
    import sys

    path = tmp_path / "broken.json"
    path.write_text("{", encoding="utf8")
    monkeypatch.setenv("CAD_CONFIG_FILE", str(path))
    for args, expected in [(["--toolset", "bad"], 2), (["config", "show"], 2), (["config", "path"], 0)]:
        result = subprocess.run(
            [sys.executable, "-m", "cad_mcp", *args], capture_output=True, timeout=15
        )
        assert result.returncode == expected and b"Traceback" not in result.stderr


def test_aud069_io_failure(monkeypatch, tmp_path, capsys):
    from pathlib import Path
    import tempfile

    monkeypatch.setenv("CAD_CONFIG_FILE", str(tmp_path / "config.json"))

    def fail(*args, **kwargs):
        raise PermissionError("denied")

    for owner, method in [(Path, "stat"), (tempfile, "NamedTemporaryFile"), (Path, "replace")]:
        with monkeypatch.context() as scope:
            scope.setattr(owner, method, fail)
            result = cli.main(["config", "set", "mode", "dxf"])
        assert result == 2 and "Traceback" not in capsys.readouterr().err
