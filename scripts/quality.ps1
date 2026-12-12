#Requires -Version 7.0
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $ruff = @('tool', 'run', '--from', 'ruff==0.14.10', 'ruff', 'check', '--no-cache')
    uv @ruff --select E9,F63,F7,F82 src tests tools
    if ($LASTEXITCODE -ne 0) { throw '全库 Ruff 基础检查失败' }

    $modules = @(
        'src/cad_mcp/cli.py', 'src/cad_mcp/config.py', 'src/cad_mcp/toolsets.py',
        'src/cad_mcp/drawing/file_names.py', 'tests/unit/test_package_layout.py'
    )
    $refactored = @(
        'src/cad_mcp/server.py', 'src/cad_mcp/service', 'src/cad_mcp/tools',
        'src/cad_mcp/drawing/native_inputs.py',
        'src/cad_mcp/drawing/acad_session.py', 'src/cad_mcp/drawing/dxf_session.py',
        'src/cad_mcp/drawing/acad_metadata.py', 'src/cad_mcp/drawing/dxf_metadata.py',
        'src/cad_mcp/drawing/acad_editing.py', 'src/cad_mcp/drawing/dxf_editing.py',
        'tests/integration/test_dxf_portable.py', 'tests/integration/test_toolsets.py'
    )
    uv @ruff @modules @refactored
    if ($LASTEXITCODE -ne 0) { throw '模块 Ruff 检查失败' }

    uv tool run --from mypy==1.19.1 mypy --cache-dir=.cache/mypy --python-version=3.11 --follow-imports=skip --strict @modules
    if ($LASTEXITCODE -ne 0) { throw 'mypy 类型检查失败' }
} finally {
    Pop-Location
}
