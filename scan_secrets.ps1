# ============================================================
# scan_secrets.ps1 — 用官方 TruffleHog v3 + 正则召回，扫描本仓库
#
# 位置：仓库根目录。用法：.\scan_secrets.ps1
# CI 里跑的是 .github/workflows/secrets.yml（同样的两段思路）。
#
# 白名单唯一来源：仓库根目录的 .secretsignore（两份扫描都读它）。
#
# 为什么不用 pip：
#   PyPI 上的 `truffleHog` 是 2019 年停更的 Python v2（只按熵扫 git 历史），
#   不是现在这个 Go 版。官方只发二进制，所以这里下载 + 校验 sha256 再运行。
#
# 用法：
#   .\scan_secrets.ps1                        # 扫当前目录，不联网验证
#   .\scan_secrets.ps1 -Path .\brain
#   .\scan_secrets.ps1 -Verify                # 联网验证（会把候选密钥发给第三方 API！）
#   .\scan_secrets.ps1 -Json                  # 输出 JSON
#   .\scan_secrets.ps1 -SkipRegex             # 只跑 TruffleHog
# ============================================================
param(
    [string]$Path = ".",   # 默认扫仓库根目录
    [string]$Version = "3.100.1",
    [switch]$Verify,
    [switch]$Json,
    [switch]$SkipRegex,
    [switch]$RegexOnly,
    [string]$ToolsRoot = (Join-Path $env:LOCALAPPDATA "dsh-tools")
)

# 白名单解析：与 tools/secretsignore.py 同语义的单一实现
. (Join-Path $PSScriptRoot "tools\secretsignore.ps1")

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

function Info($m) { Write-Host "[scan] $m" -ForegroundColor Cyan }
function Fail($m) { Write-Host "[scan] $m" -ForegroundColor Red; exit 1 }

# ---------- 0. 路径检查 ----------
$target = (Resolve-Path $Path).Path
if (-not (Test-Path $target)) { Fail "路径不存在：$Path" }
Info "目标目录：$target"

$matchers = Get-IgnoreMatchers -Candidates @(
    (Join-Path $target ".secretsignore"),
    (Join-Path $PSScriptRoot ".secretsignore")
)
if ($matchers.file) {
    Info "白名单：$($matchers.file)（$($matchers.literals.Count) 条字面量 / $($matchers.regexes.Count) 条正则）"
} else {
    Write-Host "[scan] 警告：没找到 .secretsignore，白名单为空。" -ForegroundColor Yellow
}

# ---------- 1. 已有二进制就直接用 ----------
$exe = $null
$cmd = Get-Command trufflehog -ErrorAction SilentlyContinue
if ($cmd) { $exe = $cmd.Source; Info "使用 PATH 里的 trufflehog：$exe" }

$binDir = Join-Path $ToolsRoot "trufflehog-$Version"
$localExe = Join-Path $binDir "trufflehog.exe"
if (-not $exe -and (Test-Path $localExe)) { $exe = $localExe; Info "使用已下载的：$exe" }

# ---------- 2. 没有就下载 + 校验 ----------
if (-not $exe) {
    $asset = "trufflehog_${Version}_windows_amd64.tar.gz"
    $base = "https://github.com/trufflesecurity/trufflehog/releases/download/v$Version"
    $sumsUrl = "$base/trufflehog_${Version}_checksums.txt"
    $pkgUrl = "$base/$asset"

    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    $pkg = Join-Path $binDir $asset
    $sums = Join-Path $binDir "checksums.txt"

    Info "下载校验文件…"
    Invoke-WebRequest -Uri $sumsUrl -OutFile $sums -UseBasicParsing -TimeoutSec 60

    Info "下载二进制（约 75 MB）…"
    Invoke-WebRequest -Uri $pkgUrl -OutFile $pkg -UseBasicParsing -TimeoutSec 600

    $line = Get-Content $sums | Where-Object { $_ -match [regex]::Escape($asset) }
    if (-not $line) { Fail "checksums.txt 里找不到 $asset，拒绝使用未校验的二进制" }
    $want = ($line -split '\s+')[0].ToLower()
    $got = (Get-FileHash -Path $pkg -Algorithm SHA256).Hash.ToLower()
    if ($want -ne $got) { Fail "SHA256 不匹配！期望 $want 实际 $got" }
    Info "SHA256 校验通过：$($got.Substring(0,16))…"

    Info "解压…"
    tar -xzf $pkg -C $binDir
    if (-not (Test-Path $localExe)) { Fail "解压后没找到 trufflehog.exe" }
    $exe = $localExe
}

# ---------- 3. 第 1 段：TruffleHog ----------
$code = 0
if (-not $RegexOnly) {
    $cliArgs = @("filesystem", $target, "--no-update")
    if ($Json) { $cliArgs += "--json" }
    if ($Verify) {
        Write-Host "[scan] 警告：-Verify 会把候选密钥发送给第三方 API 做验证。" -ForegroundColor Yellow
    } else {
        $cliArgs += "--no-verification"
    }

    Info "第 1 段：TruffleHog（高精度，只认已知厂商格式）…"
    # 原生程序往 stderr 打 banner，在 $ErrorActionPreference=Stop 下会被当成终止性错误
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $exe @cliArgs 2>&1 | ForEach-Object { if ($_ -notmatch '^\s*$') { Write-Host "  $_" -ForegroundColor DarkGray } }
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    Write-Host ""
    if ($code -eq 0) { Info "TruffleHog：0 命中。" }
    else {
        Write-Host "[scan] TruffleHog：有命中，请逐条研判。" -ForegroundColor Yellow
        $code = 1
    }
}

# ---------- 4. 第 2 段：正则召回 ----------
# TruffleHog 只认已知厂商的严格格式：自造的 sk-live-xxx、内部 token 它一律看不见。
# 开源前的审计恰恰更怕这种「自己发明、但确实是凭证」的字符串。
if (-not $SkipRegex) {
    Info "第 2 段：正则召回（自定义格式 / 绝对路径 / 本机用户名）…"
    $rules = @(
        @{ name = "疑似 API Key";       rx = '[A-Za-z0-9_\-]{0,8}[_-]?(api[_-]?key|token|secret)["'']?\s*[=:]\s*["''][^"'']{8,}["'']' },
        @{ name = "sk-/ghp_/AKIA 形状"; rx = '\b(sk-[A-Za-z0-9_\-]{12,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})' },
        @{ name = "Windows 绝对路径";   rx = '[A-Za-z]:\\[A-Za-z\u4e00-\u9fa5]' },
        @{ name = "POSIX 家目录";       rx = '/(Users|home)/[A-Za-z0-9_.\-]+' },
        @{ name = "本机用户名";         rx = '(?i)\bAdministrator\b' },
        @{ name = "内网 IP";            rx = '\b(10\.\d{1,3}|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b' }
    )
    $files = Get-ChildItem -Path $target -Recurse -File `
             -Include *.py,*.md,*.json,*.txt,*.cfg,*.ini,*.toml,*.yml,*.yaml,*.ps1,*.sh,*.js,*.env `
             -ErrorAction SilentlyContinue |
             Where-Object { $_.FullName -notmatch '__pycache__|_attic|\.git\\' -and $_.Length -lt 2MB }
    $hits = 0
    foreach ($file in $files) {
        # 必须用 @() 包住：单行文件时 Get-Content 返回标量，$lines[$i] 会取到第一个字符
        $lines = @(Get-Content $file.FullName -ErrorAction SilentlyContinue)
        for ($i = 0; $i -lt $lines.Count; $i++) {
            if (Test-SecretsAllowed -Line $lines[$i] -Matchers $matchers) { continue }
            foreach ($rule in $rules) {
                if ($lines[$i] -match $rule.rx) {
                    $hits++
                    Write-Host ("   [{0}] {1}:{2}  {3}" -f $rule.name,
                        $file.FullName.Replace($target, "."), ($i + 1),
                        $lines[$i].Trim().Substring(0, [Math]::Min(90, $lines[$i].Trim().Length))) -ForegroundColor Yellow
                    break
                }
            }
        }
    }
    Write-Host ""
    if ($hits -eq 0) { Info "正则召回：0 命中。" }
    else {
        Write-Host "[scan] 正则召回：$hits 条。假值请登记到 .secretsignore，不要手动删代码。" -ForegroundColor Yellow
        $code = 1
    }
}

Write-Host ""
Info "扫描完成。"
exit $code
