$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$composeFile = Join-Path $repoRoot "infra/docker-compose.e2e.yml"
$projectName = "agenticsearchengine-e2e"
$env:E2E_PROJECT_NAME = $projectName
$env:E2E_REPO_ROOT = $repoRoot
$composeArgs = @("compose", "-p", $projectName, "-f", $composeFile)
$failed = $false

function Get-Port {
  param([string]$Name, [string]$Default)
  $value = [Environment]::GetEnvironmentVariable($Name)
  if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
  return $value
}

function Invoke-Compose {
  param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
  & docker @composeArgs @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "docker compose $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
  }
}

function Wait-Http {
  param(
    [string]$Name,
    [string]$Uri,
    [int]$TimeoutSeconds = 180
  )
  $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
  do {
    try {
      $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri -TimeoutSec 5
      if ($response.StatusCode -eq 200) {
        Write-Host "$Name ready: $Uri"
        return
      }
    } catch {
      # Readiness is expected to fail while the real migrations and services boot.
    }
    Start-Sleep -Seconds 2
  } while ((Get-Date) -lt $deadline)
  throw "$Name did not become ready before the ${TimeoutSeconds}s deadline: $Uri"
}

try {
  Invoke-Compose down --volumes --remove-orphans
  Invoke-Compose config --quiet
  Invoke-Compose up --detach --build

  Wait-Http "fake provider" "http://127.0.0.1:$(Get-Port 'E2E_FAKE_PROVIDER_PORT' '18088')/health"
  Wait-Http "Java Capture" "http://127.0.0.1:$(Get-Port 'E2E_JAVA_PORT' '18085')/actuator/health"
  Wait-Http "Python Analysis API" "http://127.0.0.1:$(Get-Port 'E2E_ANALYSIS_PORT' '18090')/internal/v1/analysis/health/ready"
  Wait-Http "Next UI" "http://127.0.0.1:$(Get-Port 'E2E_WEB_PORT' '13000')/"

  Push-Location (Join-Path $repoRoot "allead-engine-web")
  try {
    npm ci
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed with exit code $LASTEXITCODE" }
    npx playwright install chromium
    if ($LASTEXITCODE -ne 0) { throw "Playwright browser installation failed with exit code $LASTEXITCODE" }
    $env:E2E_WEB_URL = "http://127.0.0.1:$(Get-Port 'E2E_WEB_PORT' '13000')"
    npx playwright test
    if ($LASTEXITCODE -ne 0) { throw "Playwright E2E failed with exit code $LASTEXITCODE" }
  } finally {
    Pop-Location
  }

  $fakeRequests = Invoke-RestMethod -Uri "http://127.0.0.1:$(Get-Port 'E2E_FAKE_PROVIDER_PORT' '18088')/requests" -TimeoutSec 10
  if ($fakeRequests.capture -lt 1 -or $fakeRequests.recommendation -lt 1 -or $fakeRequests.perception -lt 1 -or $fakeRequests.ranking -lt 1) {
    throw "Fake provider did not observe capture plus all three semantic judge calls: $($fakeRequests | ConvertTo-Json -Compress)"
  }
  Write-Host "Fake provider request counts: $($fakeRequests | ConvertTo-Json -Compress)"
} catch {
  $failed = $true
  Write-Error $_
  Write-Host "---- useful service log tails ----"
  & docker @composeArgs logs --no-color --tail=160 capture analysis-api analysis-worker fake-provider frontend
} finally {
  Invoke-Compose down --remove-orphans
}

if ($failed) { exit 1 }
Write-Host "FULL-STACK E2E PASSED"
