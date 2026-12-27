"""Offline checks for installer failures and manual smoke boundaries."""

import os
from pathlib import Path
import runpy
import time
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
MANUAL = ROOT / "tools/manual"


@pytest.mark.skipif(not shutil.which("pwsh"), reason="PowerShell 7 required")
@pytest.mark.parametrize(
    "script,fail,market",
    [
        *(("install", n, '{"marketplaces":[]}') for n in range(7)),
        *(("verify", n, "") for n in range(1, 4)),
        ("install", 0, '{"marketplaces":[{"name":"other"},{"name":"cad-mcp"}]}'),
        ("install", 0, '{"marketplaces":{}}'),
        ("install", 0, "[]"),
    ],
)
def test_aud072_074(tmp_path, script, fail, market):
    for name in [f"scripts/{script}.ps1", ".codex-plugin/plugin.json"]:
        target = tmp_path / name
        target.parent.mkdir()
        shutil.copy(ROOT / name, target)
    commands = """
$ErrorActionPreference='Stop'
$env:PYTHONDONTWRITEBYTECODE='old'
$before=$PWD.Path
$global:step=0
function Invoke-FakeCommand {
    $global:step++
    Write-Host "STEP $args"
    $global:LASTEXITCODE=if ($global:step -eq [int]$env:FAIL_AT) {9} else {0}
}
function uv { Invoke-FakeCommand uv @args }
function cad-mcp { Invoke-FakeCommand cad-mcp @args }
function codex {
    Invoke-FakeCommand codex @args
    if ($args -contains 'list') {
        if ($args -contains 'marketplace') {$env:MARKET} else {'{"installed":[]}'}
    }
}
try { & $env:CHECK_SCRIPT } finally {
    if ($PWD.Path -eq $before -and $env:PYTHONDONTWRITEBYTECODE -eq 'old') { Write-Host 'RESTORED' }
}
"""
    run = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", commands],
        cwd=tmp_path,
        env=dict(
            os.environ,
            CHECK_SCRIPT=str(tmp_path / f"scripts/{script}.ps1"),
            FAIL_AT=str(fail),
            MARKET=market,
        ),
        capture_output=True,
        encoding="utf8",
        timeout=30,
    )
    assert "RESTORED" in run.stdout
    invalid = market in ('{"marketplaces":{}}', "[]")
    if fail or invalid:
        assert run.returncode and "完成" not in run.stdout, run.stdout
        assert run.stdout.count("STEP ") == (fail or 2)
    else:
        assert run.returncode == 0, run.stderr
        assert run.stdout.count("marketplace add") == int("other" not in market)


def test_aud075(tmp_path):
    config = tmp_path / "bad.json"
    config.write_text("{", encoding="utf8")
    command = """import os,runpy
runpy.run_path('tests/conftest.py')
from cad_mcp import server
assert os.environ['CAD_MODE']=='dxf' and os.environ['CAD_MCP_TOOLSET']=='all'
assert len(server._FULL_TOOL_REGISTRY)==116
"""
    subprocess.run(
        [sys.executable, "-c", command],
        cwd=ROOT,
        env=dict(
            os.environ,
            CAD_MODE="acad",
            CAD_MCP_TOOLSET="review",
            CAD_MCP_RUN_ACAD_INTEGRATION="0",
            CAD_CONFIG_FILE=str(config),
            CAD_LOG_DIR=str(tmp_path),
            CAD_DRAWINGS_DIR=str(tmp_path),
        ),
        check=True,
        timeout=30,
    )
    assert list(tmp_path.iterdir()) == [config]
    assert config.read_bytes() == b"{"


@pytest.mark.parametrize(
    "mode", ["review", "webcodex", "error", "missing", "wrong", "timeout", "badjson"]
)
def test_aud078_080_093(monkeypatch, tmp_path, capsys, mode):
    smoke = runpy.run_path(str(MANUAL / "smoke_stdio.py"))
    main = smoke["main"]
    fake = r"""
import json,sys,os,time
assert os.environ["CAD_MCP_TOOLSET"]=="all"
mode=sys.argv[1]
sys.stdin.readline()
sys.stderr.write("x"*2000000)
if mode=="timeout": time.sleep(45)
if mode=="badjson": print("[",flush=True)
print(json.dumps(dict(jsonrpc="2.0",method="notice")))
r=dict(id=1,jsonrpc="2.0")
if mode=="error": r["error"]={"code":-1,"message":"oops"}
elif mode!="missing": r["result"]={"serverInfo":{"name":"wrong" if mode=="wrong" else "cad_mcp"}}
print(json.dumps(r),flush=True)
sys.stdin.readline()
sys.stdin.readline()
tools=json.load(open("docs/tool-schemas.json",encoding="utf8"))["tools"]
print(json.dumps(dict(id=2,jsonrpc="2.0",result={"tools":tools})),flush=True)
sys.stdin.read()
"""
    monkeypatch.setenv("CAD_MCP_TOOLSET", mode)
    monkeypatch.setattr(sys, "argv", ["smoke_stdio.py"])
    monkeypatch.setitem(
        main.__globals__, "_command", lambda installed: [sys.executable, "-c", fake, mode]
    )
    monkeypatch.setitem(main.__globals__, "PLUGIN_ROOT", ROOT)
    monkeypatch.setitem(main.__globals__, "TIMEOUT", 1.5 if mode == "timeout" else 20)
    children = []
    spawn = subprocess.Popen

    def capture(*args, **kwargs):
        children.append(spawn(*args, **kwargs))
        return children[-1]

    monkeypatch.setattr(subprocess, "Popen", capture)
    start = time.monotonic()
    if mode in ("review", "webcodex"):
        main()
        assert "116" in capsys.readouterr().out
    else:
        with pytest.raises((RuntimeError, ValueError, TimeoutError)):
            main()
        assert "[PASS] initialize" not in capsys.readouterr().out
    assert time.monotonic() - start < 30 and os.environ["CAD_MCP_TOOLSET"] == mode
    (child,) = children
    assert child.returncode is not None
    assert child.stdin.closed and child.stdout.closed and child.stderr.closed


def test_aud081_error():
    smoke = runpy.run_path(str(MANUAL / "smoke_cad.py"))
    with pytest.raises(RuntimeError, match="绘制.*conflict"):
        smoke["_handle"]("绘制", '{"ok":false,"error":"conflict"}')


@pytest.mark.parametrize("owned", [True, False])
def test_aud082(tmp_path, owned):
    from types import SimpleNamespace
    from unittest.mock import Mock

    helpers = runpy.run_path(str(MANUAL / "smoke_acad.py"))
    path = tmp_path / "test.dwg"
    backend = SimpleNamespace(doc=None, current_path=path, _own_document=True)
    backend.close_document = Mock(side_effect=lambda save: setattr(backend, "doc", None))
    with pytest.raises(RuntimeError, match="failure" if owned else "拒绝关闭"):
        with helpers["test_drawing"](backend, path):
            backend.doc = object()
            backend._owned_doc = backend.doc if owned else object()
            helpers["checked"]("绘图", '{"ok":false,"error":"failure"}')
    assert backend.close_document.call_count == int(owned)


@pytest.mark.parametrize("opt", [[], ["-O"]])
@pytest.mark.parametrize("reason", ["many", "nonempty", "undo"])
def test_aud083(tmp_path, opt, reason):
    code = r"""
import runpy,sys,os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
docs=[]
collection=NS(Item=docs.__getitem__,Count=0)
backend=Mock()
backend._connect.return_value=NS(Documents=collection)
def create(path):
    doc=NS(Name="New",FullName="",ModelSpace=NS(Count=int(sys.argv[2]=="nonempty")),Saved=False,
           Activate=Mock(),GetVariable=lambda key:0)
    docs.append(doc)
    backend.doc=backend._owned_doc=doc
    if sys.argv[2]=="many":
        docs.append(doc)
    collection.Count=len(docs)
backend.new_drawing=create
backend._begin_undo.return_value=False
backend._own_document=True
backend.close_document.side_effect=lambda save:setattr(backend,"doc",None)
sys.modules.update({"pythoncom":Mock(),"win32com.client":Mock(),
   "cad_mcp.drawing.autocad":Mock(AcadBackend=lambda directory:backend),
   "cad_mcp.drawing.native_extend":NS(SETTINGS=[],_command=None,_snapshot=None,set_short_variable=None)})
main=runpy.run_path(sys.argv[1])["main"]
main.__globals__["ROOT"]=Path.cwd()
os.environ["CAD_MCP_RUN_ACAD_INTEGRATION"]="1"
print("RESULT",main(),backend._send_command_and_wait.call_count,
      backend.msp.AddLine.call_count,backend.close_document.call_count)
"""
    result = subprocess.run(
        [sys.executable, *opt, "-c", code, str(MANUAL / "diagnose_native_extend.py"), reason],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf8",
        timeout=30,
        check=True,
    )
    assert f"RESULT 1 0 0 {int(reason == 'undo')}" in result.stdout, result.stdout
    assert "original_settings_and_ucs_restored" not in result.stdout
    assert {
        "many": "Cannot uniquely",
        "nonempty": "unexpectedly contains",
        "undo": "Cannot create setup",
    }[reason] in result.stdout


@pytest.mark.parametrize(
    "script", ["smoke_cad", "smoke_new_capabilities", "smoke_acad_new_capabilities"]
)
def test_aud085(tmp_path, script):
    import concurrent.futures

    directory = tmp_path / "tools/manual"
    directory.mkdir(parents=True)
    path = directory / (script + ".py")
    shutil.copy(MANUAL / path.name, path)
    old = (
        tmp_path
        / ".cache/manual"
        / {
            "smoke_cad": "cad",
            "smoke_new_capabilities": "new-capabilities",
            "smoke_acad_new_capabilities": "acad-new",
        }[script]
    )
    old.mkdir(parents=True)
    sentinel = old / "keep"
    sentinel.write_text("original", encoding="utf8")
    # Stop each subprocess at its first application import. No real COM is reachable.
    code = r"""
import sys,runpy,os
class Stop:
    def find_spec(self,fullname,path=None,target=None):
        if fullname=="cad_mcp":
            print(os.environ["CAD_MODE"],os.environ["CAD_MCP_TOOLSET"])
            raise SystemExit(0)
sys.meta_path.insert(0,Stop())
main=runpy.run_path(sys.argv[1])["main"]
print("imported")
main()
"""

    def run(i):
        return subprocess.run(
            [sys.executable, "-c", code, str(path)],
            cwd=tmp_path,
            env=dict(os.environ, CAD_RUN_ACAD_TESTS="1", CAD_MCP_TOOLSET="layout", CAD_MODE="acad"),
            capture_output=True,
            encoding="utf8",
            check=True,
            timeout=30,
        ).stdout.splitlines()

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        a, b = pool.map(run, [1, 2])
    assert a[0] == b[0] == "imported"
    assert a[1] != b[1] and a[2] == b[2] == "dxf all"
    assert sentinel.read_text(encoding="utf8") == "original"
