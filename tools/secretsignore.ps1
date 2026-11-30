# ============================================================
# secretsignore.ps1 —— .secretsignore 的唯一解析实现（PowerShell 侧）
#
# 语义与 tools/secretsignore.py 完全一致：
#   * 每行一条；空行与 # 注释忽略
#   * 默认按**行内字面子串**匹配（.Contains，区分大小写）
#   * 以 re: 开头则当正则（.IsMatch）
#   * 命中任一规则即"放行该行"
#
# 由 scan_secrets.ps1 dot-source 使用；也可独立跑 probe 做契约比对：
#   powershell -NoProfile -ExecutionPolicy Bypass -File tools/secretsignore.ps1 `
#              -ProbeFile cases.txt -Ignore .secretsignore
# ============================================================
param(
    [string]$ProbeFile,
    [string]$Text,
    [string]$Ignore = ".secretsignore"
)

function Get-IgnoreMatchers {
    param([string[]]$Candidates)

    $lits = New-Object System.Collections.Generic.List[string]
    $rxs = New-Object System.Collections.Generic.List[regex]
    $used = $null
    foreach ($p in $Candidates) {
        if ($p -and (Test-Path $p)) { $used = $p; break }
    }
    if (-not $used) { return @{ literals = $lits; regexes = $rxs; file = $null } }

    # -Encoding UTF8 在 PS 5.1 会把 BOM 也当内容，这里手工剥掉
    foreach ($line in (Get-Content $used -Encoding UTF8 -ErrorAction SilentlyContinue)) {
        $t = $line.Trim()
        if ($t.Length -gt 0 -and $t[0] -eq [char]0xFEFF) { $t = $t.Substring(1).Trim() }
        if (-not $t -or $t.StartsWith("#")) { continue }
        if ($t.StartsWith("re:")) { $rxs.Add([regex]::new($t.Substring(3))) }
        else { $lits.Add($t) }
    }
    return @{ literals = $lits; regexes = $rxs; file = $used }
}

function Test-SecretsAllowed {
    param([string]$Line, $Matchers)

    if ($null -eq $Line) { return $false }
    foreach ($l in $Matchers.literals) {
        if ($Line.Contains($l)) { return $true }      # String.Contains 区分大小写
    }
    foreach ($r in $Matchers.regexes) {
        if ($r.IsMatch($Line)) { return $true }
    }
    return $false
}

# ---- 独立运行时的 probe 模式（供契约测试调用）----
if ($PSCommandPath -and $ProbeFile) {
    $m = Get-IgnoreMatchers @($Ignore)
    $lines = @(Get-Content $ProbeFile -Encoding UTF8 -ErrorAction SilentlyContinue)
    foreach ($l in $lines) {
        if (Test-SecretsAllowed $l $m) { Write-Output "1" } else { Write-Output "0" }
    }
    exit 0
} elseif ($PSCommandPath -and $Text) {
    $m = Get-IgnoreMatchers @($Ignore)
    if (Test-SecretsAllowed $Text $m) { Write-Output "1" } else { Write-Output "0" }
    exit 0
}
