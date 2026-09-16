param(
    [string]$ProjectName = 'agenticsearchengine-performance',
    [int[]]$Sizes = @(100, 500, 1000),
    [int]$TimeoutSecondsPerRun = 1800,
    [switch]$KeepStack,
    [string]$OutputPath
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$composeFile = Join-Path $repoRoot 'infra/docker-compose.e2e.yml'
$performanceFile = Join-Path $repoRoot 'infra/docker-compose.performance.yml'
$composeArgs = @('compose', '-p', $ProjectName, '-f', $composeFile, '-f', $performanceFile)
$webBaseUrl = 'http://127.0.0.1:18085'
$fakeProviderUrl = 'http://127.0.0.1:18088'
$analysisUrl = 'http://127.0.0.1:18090'
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession

function Invoke-Compose {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    & docker @composeArgs @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Wait-Http {
    param([string]$Name, [string]$Uri, [int]$TimeoutSeconds = 180)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri -TimeoutSec 5
            if ($response.StatusCode -eq 200) { return }
        } catch {}
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)
    throw "$Name did not become ready before the ${TimeoutSeconds}s deadline"
}

function Invoke-Json {
    param(
        [ValidateSet('Get', 'Post', 'Put')][string]$Method,
        [string]$Path,
        $Body,
        [switch]$Mutating,
        [string]$IdempotencyKey
    )
    $headers = @{}
    if ($Mutating) {
        $csrf = Invoke-RestMethod -Method Get -Uri "$webBaseUrl/api/v1/auth/csrf" -WebSession $session
        $headers[$csrf.headerName] = $csrf.token
    }
    if ($IdempotencyKey) { $headers['Idempotency-Key'] = $IdempotencyKey }
    $params = @{ Method = $Method; Uri = "$webBaseUrl$Path"; WebSession = $session; Headers = $headers }
    if ($null -ne $Body) {
        $params.ContentType = 'application/json; charset=utf-8'
        $params.Body = $Body | ConvertTo-Json -Depth 30 -Compress
    }
    return Invoke-RestMethod @params
}

function New-Queries([Guid]$WorkspaceId, [int]$Count, [int]$Size) {
    $queries = [System.Collections.Generic.List[object]]::new()
    for ($index = 1; $index -le $Count; $index++) {
        $queries.Add((Invoke-Json -Method Post -Path "/api/v1/workspaces/$WorkspaceId/queries" -Body @{
            queryText = "Qual CRM você recomenda para uma pequena equipe B2B? Perfil de performance $Size item $index."
            label = "performance-$Size-$index"
        } -Mutating))
    }
    return @($queries)
}

function Get-FakeCounts {
    return Invoke-RestMethod -Uri "$fakeProviderUrl/requests" -TimeoutSec 10
}

if ($Sizes.Count -eq 0 -or ($Sizes | Where-Object { $_ -notin @(100, 500, 1000) }).Count -gt 0) {
    throw 'Sizes must contain only 100, 500, or 1000.'
}

$results = [System.Collections.Generic.List[object]]::new()
$failed = $false
try {
    Invoke-Compose down --volumes --remove-orphans
    Invoke-Compose config --quiet
    Invoke-Compose up --detach --build
    Wait-Http 'fake provider' "$fakeProviderUrl/health"
    Wait-Http 'Java Capture' "$webBaseUrl/actuator/health"
    Wait-Http 'Python Analysis API' "$analysisUrl/internal/v1/analysis/health/ready"

    $suffix = ([Guid]::NewGuid()).ToString('N')
    $identity = @{
        email = "performance-$suffix@example.invalid"
        password = "Performance-$suffix-X"
        displayName = 'Performance Benchmark'
        organizationName = "Performance $suffix"
    }
    Invoke-Json -Method Post -Path '/api/v1/auth/register' -Body $identity -Mutating | Out-Null
    $profile = Invoke-Json -Method Get -Path '/api/v1/auth/me'
    $organizationId = $profile.memberships[0].organizationId
    $workspace = Invoke-Json -Method Post -Path '/api/v1/workspaces' -Body @{
        organizationId = $organizationId
        name = 'Performance Workspace'
        slug = "performance-$suffix"
    } -Mutating
    $owned = Invoke-Json -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities" -Body @{
        canonicalName = 'AcmeCRM'
        role = 'OWNED'
    } -Mutating
    Invoke-Json -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities/$($owned.id)/aliases" -Body @{ alias = 'Acme CRM' } -Mutating | Out-Null
    Invoke-Json -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities" -Body @{
        canonicalName = 'BetaCRM'
        role = 'COMPETITOR'
    } -Mutating | Out-Null
    $capabilities = @(Invoke-Json -Method Get -Path "/api/v1/workspaces/$($workspace.id)/available-targets")
    if (-not ($capabilities | Where-Object { $_.model -eq 'e2e-gemini' -and $_.operational -eq $true })) {
        throw 'e2e-gemini is not operational in the benchmark stack'
    }
    $target = @(Invoke-Json -Method Put -Path "/api/v1/workspaces/$($workspace.id)/targets" -Body @{ targets = @(@{
        provider = 'gemini'; surface = 'generate-content'; model = 'e2e-gemini'; credentialProfileId = 'gemini'; options = @{}
    }) } -Mutating)[0]
    $protocol = Invoke-Json -Method Post -Path "/api/v1/workspaces/$($workspace.id)/protocol-variants" -Body @{
        protocolKey = 'performance'; version = '1.0'; instructions = 'Answer from observable evidence.'; webSearch = 'OFF'; maxOutputTokens = 512
    } -Mutating

    foreach ($size in $Sizes) {
        $queryCount = [int]($size / 100)
        $queries = New-Queries $workspace.id $queryCount $size
        $before = Get-FakeCounts
        $stopwatch = [Diagnostics.Stopwatch]::StartNew()
        $execution = Invoke-Json -Method Post -Path "/api/v1/workspaces/$($workspace.id)/executions" -Body @{
            workspaceQueryIds = @($queries | ForEach-Object { $_.id })
            targetIds = @($target.id)
            protocolVariantIds = @($protocol.id)
            repetitions = 100
            locale = @{ language = 'pt-BR'; country = 'BR'; timezone = 'America/Sao_Paulo'; city = 'São Paulo'; region = 'SP' }
            analysisProfile = @{ schemaVersion = 'analysis-profile/1.0'; analyzers = @('entity_mention', 'recommendation', 'perception', 'ranking', 'citation_attribution') }
        } -Mutating -IdempotencyKey ([Guid]::NewGuid().ToString())
        $deadline = (Get-Date).AddSeconds($TimeoutSecondsPerRun)
        do {
            Start-Sleep -Seconds 2
            $detail = Invoke-Json -Method Get -Path "/api/v1/workspaces/$($workspace.id)/executions/$($execution.id)"
            if ($detail.status -in @('COMPLETED', 'PARTIAL_FAILED', 'FAILED', 'CANCELLED')) { break }
        } while ((Get-Date) -lt $deadline)
        $stopwatch.Stop()
        $after = Get-FakeCounts
        $captureDelta = $after.capture - $before.capture
        $recommendationDelta = $after.recommendation - $before.recommendation
        $perceptionDelta = $after.perception - $before.perception
        $rankingDelta = $after.ranking - $before.ranking
        if ($detail.status -ne 'COMPLETED' -or $detail.logicalSamples -ne $size -or
            $detail.capture.succeeded -ne $size -or $detail.analysis.succeeded -ne $size -or
            $captureDelta -ne $size -or $recommendationDelta -ne $size -or
            $perceptionDelta -ne $size -or $rankingDelta -ne $size) {
            throw "Performance run $size did not preserve correctness: $($detail | ConvertTo-Json -Depth 10 -Compress)"
        }
        $results.Add([pscustomobject]@{
            logical_samples = $size
            duration_seconds = [math]::Round($stopwatch.Elapsed.TotalSeconds, 3)
            capture_requests = $captureDelta
            recommendation_judges = $recommendationDelta
            perception_judges = $perceptionDelta
            ranking_judges = $rankingDelta
            execution_id = $execution.id
            status = $detail.status
        })
    }
} catch {
    $failed = $true
    Write-Error $_
    & docker @composeArgs logs --no-color --tail=160 capture analysis-api analysis-worker fake-provider
} finally {
    if (-not $KeepStack) { Invoke-Compose down --remove-orphans }
}

$payload = [pscustomobject]@{
    generated_at = [DateTime]::UtcNow.ToString('o')
    project = $ProjectName
    results = @($results)
}
$payload | ConvertTo-Json -Depth 10
if ($OutputPath) {
    $payload | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 -Path $OutputPath
}
if ($failed) { exit 1 }
