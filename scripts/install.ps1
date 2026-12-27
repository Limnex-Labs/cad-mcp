#Requires -Version 7.0
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$repoRoot = Split-Path -Parent $PSScriptRoot
$manifest = Get-Content -LiteralPath (Join-Path $repoRoot '.codex-plugin\plugin.json') -Raw -Encoding UTF8 | ConvertFrom-Json

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw '未找到 uv。请先安装 uv，然后重新运行本脚本。'
}

uv tool install --force $repoRoot
if ($LASTEXITCODE -ne 0) { throw "uv tool install --force $repoRoot 失败 ($LASTEXITCODE)" }

if (Get-Command codex -ErrorAction SilentlyContinue) {
    $response = codex plugin marketplace list --json
    if ($LASTEXITCODE -ne 0) { throw "市场查询失败 ($LASTEXITCODE)" }
    $marketplaces = $response | ConvertFrom-Json -NoEnumerate
    if ($marketplaces -isnot [PSCustomObject] -or $marketplaces.marketplaces -isnot [array]) {
        throw '市场列表格式错误'
    }
    foreach ($market in $marketplaces.marketplaces) {
        if ($market.name -isnot [string] -or [string]::IsNullOrWhiteSpace($market.name)) {
            throw '市场名称格式错误'
        }
    }
    if ($marketplaces.marketplaces | Where-Object { $_.name -eq 'cad-mcp' }) {
        Write-Host 'CAD MCP 插件市场已经登记，跳过重复添加。'
    } else {
        codex plugin marketplace add $repoRoot
        if ($LASTEXITCODE -ne 0) { throw "codex plugin marketplace add $repoRoot 失败 ($LASTEXITCODE)" }
    }

    $response = codex plugin list --json
    if ($LASTEXITCODE -ne 0) { throw "插件查询失败 ($LASTEXITCODE)" }
    $plugins = $response | ConvertFrom-Json -NoEnumerate
    if ($plugins -isnot [PSCustomObject] -or $plugins.installed -isnot [array]) {
        throw '插件列表格式错误'
    }
    $installedPlugin = $plugins.installed | Where-Object { $_.pluginId -eq 'cad-mcp@cad-mcp' }
    if ($installedPlugin -and $installedPlugin.version -eq $manifest.version) {
        Write-Host "CAD MCP 插件 $($manifest.version) 已安装，跳过重复安装。"
    } else {
        codex plugin add cad-mcp@cad-mcp
        if ($LASTEXITCODE -ne 0) { throw "codex plugin add cad-mcp@cad-mcp 失败 ($LASTEXITCODE)" }
    }
} else {
    Write-Warning '未找到 Codex CLI，已跳过插件市场登记与插件安装。MCP 命令已经安装。'
}

cad-mcp config show
if ($LASTEXITCODE -ne 0) { throw "cad-mcp config show 失败 ($LASTEXITCODE)" }
Write-Host '安装完成。请重启 Codex 或新建任务，以加载 CAD MCP 插件。'
