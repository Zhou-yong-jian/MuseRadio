[CmdletBinding()]
param(
    [switch]$OpenBrowser
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$webRoot = Join-Path $projectRoot 'web'
$envFile = Join-Path $projectRoot '.env'
$logRoot = Join-Path $projectRoot 'data\logs'

function Import-MuseRadioEnv {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#') -or -not $trimmed.Contains('=')) {
            continue
        }
        $name, $value = $trimmed.Split('=', 2)
        $name = $name.Trim()
        $value = $value.Trim().Trim('"').Trim("'")
        if ($name -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
            throw "Invalid environment variable name in .env: $name"
        }
        if ([Environment]::GetEnvironmentVariable($name, 'Process') -eq $null) {
            [Environment]::SetEnvironmentVariable($name, $value, 'Process')
        }
    }
}

function Resolve-FirstExecutable {
    param([string[]]$Candidates)

    foreach ($candidate in $Candidates) {
        if (-not $candidate) {
            continue
        }
        if (Test-Path -LiteralPath $candidate) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
        $command = Get-Command $candidate -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command) {
            return $command.Source
        }
    }
    return $null
}

Import-MuseRadioEnv -Path $envFile
New-Item -ItemType Directory -Path $logRoot -Force | Out-Null

$uvicorn = Resolve-FirstExecutable -Candidates @(
    (Join-Path $env:USERPROFILE '.conda\envs\museradio\Scripts\uvicorn.exe'),
    'uvicorn.exe',
    'uvicorn'
)
if (-not $uvicorn) {
    throw 'MuseRadio Python environment was not found. Create the museradio Conda environment first.'
}

$node = Resolve-FirstExecutable -Candidates @(
    'node.exe',
    'node',
    (Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe')
)
if (-not $node) {
    throw 'Node.js was not found. Install Node.js 22 or run this project from Codex.'
}

$vinext = Join-Path $webRoot 'node_modules\vinext\dist\cli.js'
if (-not (Test-Path -LiteralPath $vinext)) {
    throw 'Web dependencies are missing. Install them in the web directory before starting.'
}

$apiOut = Join-Path $logRoot 'api.out.log'
$apiError = Join-Path $logRoot 'api.error.log'
$webOut = Join-Path $logRoot 'web.out.log'
$webError = Join-Path $logRoot 'web.error.log'

$apiProcess = $null
$webProcess = $null
try {
    $apiProcess = Start-Process -FilePath $uvicorn `
        -ArgumentList @('museradio.api:app', '--host', '127.0.0.1', '--port', '8000') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $apiOut -RedirectStandardError $apiError
    $webProcess = Start-Process -FilePath $node `
        -ArgumentList @($vinext, 'dev', '--host', '127.0.0.1') `
        -WorkingDirectory $webRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $webOut -RedirectStandardError $webError

    $deadline = [DateTime]::UtcNow.AddMinutes(5)
    $readiness = $null
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($apiProcess.HasExited) {
            throw "MuseRadio API exited during startup. See $apiError"
        }
        if ($webProcess.HasExited) {
            throw "MuseRadio Web exited during startup. See $webError"
        }
        try {
            $readiness = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/v1/readiness' -TimeoutSec 3
            break
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $readiness) {
        throw "MuseRadio API did not become ready within five minutes. See $apiError"
    }

    Write-Host ''
    Write-Host 'MuseRadio is running:' -ForegroundColor Green
    Write-Host '  Web:  http://localhost:3000/'
    Write-Host '  API:  http://127.0.0.1:8000/docs'
    Write-Host '  Logs: ' $logRoot
    Write-Host ''
    Write-Host 'Integration readiness:'
    $readiness | ConvertTo-Json -Depth 5

    if ($OpenBrowser) {
        Start-Process 'http://localhost:3000/'
    }

    while (-not $apiProcess.HasExited -and -not $webProcess.HasExited) {
        Start-Sleep -Seconds 1
    }
    if ($apiProcess.HasExited) {
        throw "MuseRadio API stopped unexpectedly. See $apiError"
    }
    throw "MuseRadio Web stopped unexpectedly. See $webError"
} finally {
    foreach ($process in @($apiProcess, $webProcess)) {
        if ($process -and -not $process.HasExited) {
            Stop-Process -Id $process.Id -Force
        }
    }
}
