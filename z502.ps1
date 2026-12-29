# SPDX-License-Identifier: GPL-2.0-or-later
<#
.SYNOPSIS
    Nikon Z50II C1.03 QEMU one-line Windows wrapper (WSL).

.DESCRIPTION
    Run from the repository root. Every path is derived from $PSScriptRoot, so
    no private host path is written into this file. Interactive launches always
    add --dx-pattern colorbars --battery-standin and put the QMP Unix socket at
    the WSL native path /tmp/z502.sock.

    Actions:
      build      WSL offline QEMU build (tools/build.py)
      webui      QEMU + WebUI one-click (tools/launch_z502.py --webui)
      run        QEMU only, same automatic flags
      verify     Windows gates: check_project, audit_release_readiness --strict,
                 tools/m7_evidence.py
      movie      M7 stock movie live probe (tests/m7_movie_live.py) + m7_evidence
      smoke      tools/run_smoke_suite.py --wsl-quick
      dashboard  tools/dashboard.py
      evidence   tools/m7_evidence.py only
      help       this text

.EXAMPLE
    .\z502.ps1 build
    .\z502.ps1 webui
    .\z502.ps1 verify
    .\z502.ps1 movie
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Position = 0)]
    [ValidateSet('build', 'webui', 'run', 'verify', 'movie', 'smoke', 'dashboard', 'evidence', 'help')]
    [string]$Action = 'help',

    [int]$Jobs = 12,
    [int]$Port = 8765,
    [string]$Mode = '',
    [string]$ZPlugin = '',
    [string]$Profile = 'stock',
    [string]$Qemu = '',
    [string]$NandSeed = '',
    [int]$RecordSeconds = 0,
    [int]$StopSeconds = 0,
    [switch]$KeepSession,
    [switch]$DryRun,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs = @()
)

$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$env:PYTHONUTF8 = '1'
$env:WSL_UTF8 = '1'
$qmpSocket = '/tmp/z502.sock'
$evidenceProfiles = @('v11-0000', 'v11-00ea', 'v11-20fa', 'v10-00ee', 'v11-00ee', 'v11-07fa', 'v12-30ee')

function Show-Usage {
    Write-Host @'
Nikon Z50II C1.03 QEMU one-line wrapper (Windows -> WSL)

  .\z502.ps1 build     [-Jobs N]                  WSL offline QEMU build
  .\z502.ps1 webui     [-Port N] [-Mode M]        QEMU + WebUI: auto --dx-pattern colorbars
                       [-ZPlugin PATH]            --battery-standin --qmp-socket /tmp/z502.sock
                       [-Qemu PATH] [-NandSeed PATH]
  .\z502.ps1 run       [-Mode M] [-ZPlugin PATH]  QEMU only, same automatic flags
  .\z502.ps1 verify                                check_project + audit_release_readiness
                                                  --strict + tools/m7_evidence.py
  .\z502.ps1 movie     [-Profile NAME]            M7 movie live probe + m7_evidence
  .\z502.ps1 smoke                                tools/run_smoke_suite.py --wsl-quick
  .\z502.ps1 dashboard                            tools/dashboard.py
  .\z502.ps1 evidence                             tools/m7_evidence.py only
  .\z502.ps1 help                                 this text

Extra arguments after the action are passed to the underlying command.
'@
}

function Get-LinuxProjectPath {
    $value = (& wsl.exe --exec wslpath -a -- $project | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $value.StartsWith('/')) {
        throw 'Could not translate the repository path to a WSL path (wslpath failed).'
    }
    return $value
}

function ConvertTo-LinuxPath {
    param([Parameter(Mandatory = $true)][string]$Path)
    $value = (& wsl.exe --exec wslpath -a -- $Path | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $value.StartsWith('/')) {
        throw "Could not translate path to a WSL path: $Path"
    }
    return $value
}

function Invoke-WslPython {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    & wsl.exe --exec python3 @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "WSL python3 command failed (exit $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

function Invoke-WinPython {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    & python @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Windows python command failed (exit $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

function Invoke-QemuLaunch {
    param([Parameter(Mandatory = $true)][bool]$WithWebui)

    $linuxProject = Get-LinuxProjectPath
    $launchArgs = @(
        '-B', "$linuxProject/tools/launch_z502.py",
        '--config', "$linuxProject/.local/config.json",
        '--lens',
        '--battery-standin',
        '--dx-pattern', 'colorbars',
        '--qmp-socket', $qmpSocket
    )
    if ($WithWebui) { $launchArgs += @('--webui', '--webui-port', "$Port") }
    if ($Mode) { $launchArgs += @('--mode', $Mode) }
    if ($ZPlugin) { $launchArgs += @('--zplugin', (ConvertTo-LinuxPath $ZPlugin)) }
    if ($Qemu) { $launchArgs += @('--qemu', (ConvertTo-LinuxPath $Qemu)) }
    if ($NandSeed) { $launchArgs += @('--nand-seed', (ConvertTo-LinuxPath $NandSeed)) }
    elseif (($ExtraArgs -notcontains '--nand-seed') -and (Test-Path -LiteralPath (Join-Path $project '.local\seeds\nand.img'))) {
        $launchArgs += @('--nand-seed', (ConvertTo-LinuxPath (Join-Path $project '.local\seeds\nand.img')))
    }
    if ($KeepSession) { $launchArgs += '--keep-session' }
    if ($DryRun) { $launchArgs += '--dry-run' }
    if ($ExtraArgs.Count -gt 0) { $launchArgs += $ExtraArgs }

    # Drop a socket left behind by an interrupted run; QEMU binds this path itself.
    & wsl.exe --exec rm -f -- $qmpSocket
    if ($LASTEXITCODE -ne 0) { throw "Could not clean the WSL QMP socket: $qmpSocket" }
    Invoke-WslPython -Arguments $launchArgs
}

switch ($Action) {
    'help' { Show-Usage }
    'build' {
        $linuxProject = Get-LinuxProjectPath
        $buildArgs = @('-B', "$linuxProject/tools/build.py", '--jobs', "$Jobs")
        if ($ExtraArgs.Count -gt 0) { $buildArgs += $ExtraArgs }
        if ($DryRun) { Write-Host ("wsl.exe --exec python3 " + ($buildArgs -join ' ')) }
        else { Invoke-WslPython -Arguments $buildArgs }
    }
    'webui' { Invoke-QemuLaunch -WithWebui $true }
    'run' { Invoke-QemuLaunch -WithWebui $false }
    'verify' {
        $steps = @(
            @('tools/check_project.py'),
            @('tools/audit_release_readiness.py', '--repo', '.', '--strict'),
            @('tools/m7_evidence.py')
        )
        if ($DryRun) {
            foreach ($step in $steps) { Write-Host ("python " + ($step -join ' ')) }
        }
        else {
            Push-Location $project
            try {
                foreach ($step in $steps) { Invoke-WinPython -Arguments $step }
            }
            finally { Pop-Location }
        }
    }
    'movie' {
        $linuxProject = Get-LinuxProjectPath
        $movieArgs = @('-B', "$linuxProject/tests/m7_movie_live.py", '--contact')
        if ($Profile -eq 'stock') { $movieArgs += '--stock-menu' }
        else { $movieArgs += @('--profile', $Profile) }
        if ($RecordSeconds -gt 0) { $movieArgs += @('--record-seconds', "$RecordSeconds") }
        if ($StopSeconds -gt 0) { $movieArgs += @('--stop-seconds', "$StopSeconds") }
        if ($ExtraArgs.Count -gt 0) { $movieArgs += $ExtraArgs }
        if ($DryRun) { Write-Host ("wsl.exe --exec python3 " + ($movieArgs -join ' ')) }
        else {
            Invoke-WslPython -Arguments $movieArgs
            if ($Profile -eq 'stock' -or $evidenceProfiles -contains $Profile) {
                $evArgs = @('tools/m7_evidence.py')
                if ($Profile -ne 'stock') { $evArgs += @('--profile', $Profile) }
                Push-Location $project
                try { Invoke-WinPython -Arguments $evArgs }
                finally { Pop-Location }
            }
            else {
                Write-Host "note: tools/m7_evidence.py has no profile $Profile; run it separately."
            }
        }
    }
    'smoke' {
        $linuxProject = Get-LinuxProjectPath
        $smokeArgs = @('-B', "$linuxProject/tools/run_smoke_suite.py", '--wsl-quick')
        if ($ExtraArgs.Count -gt 0) { $smokeArgs += $ExtraArgs }
        Invoke-WslPython -Arguments $smokeArgs
    }
    'dashboard' {
        Push-Location $project
        try { Invoke-WinPython -Arguments (@('tools/dashboard.py') + $ExtraArgs) }
        finally { Pop-Location }
    }
    'evidence' {
        $evArgs = @('tools/m7_evidence.py')
        if ($Profile -ne 'stock') { $evArgs += @('--profile', $Profile) }
        if ($ExtraArgs.Count -gt 0) { $evArgs += $ExtraArgs }
        Push-Location $project
        try { Invoke-WinPython -Arguments $evArgs }
        finally { Pop-Location }
    }
    default { Show-Usage }
}
