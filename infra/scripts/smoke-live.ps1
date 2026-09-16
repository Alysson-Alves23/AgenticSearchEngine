param(
    [string]$BaseUrl = 'http://127.0.0.1:8085',
    [ValidateSet('openai', 'gemini')][string]$Provider = 'gemini',
    [string]$Model,
    [string]$CredentialProfileId,
    [int]$TimeoutSeconds = 900
)

$ErrorActionPreference = 'Stop'

if (-not $Model) {
    $Model = if ($Provider -eq 'gemini') { $env:GEMINI_MODEL } else { $env:OPENAI_MODEL }
}
if (-not $Model) {
    throw 'Use -Model ou defina OPENAI_MODEL/GEMINI_MODEL. Este script faz chamadas reais que podem gerar cobrança.'
}
if (-not $CredentialProfileId) {
    $CredentialProfileId = if ($Provider -eq 'gemini') { 'gemini' } else { 'default' }
}

$surface = if ($Provider -eq 'gemini') { 'generate-content' } else { 'responses-api' }
$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession

function Invoke-JsonApi {
    param(
        [ValidateSet('Get', 'Post', 'Put')][string]$Method,
        [string]$Path,
        $Body,
        [switch]$Mutating,
        [string]$IdempotencyKey
    )

    $headers = @{}
    if ($Mutating) {
        $csrf = Invoke-RestMethod -Method Get -Uri "$BaseUrl/api/v1/auth/csrf" -WebSession $session
        $headers[$csrf.headerName] = $csrf.token
    }
    if ($IdempotencyKey) {
        $headers['Idempotency-Key'] = $IdempotencyKey
    }
    $params = @{
        Method = $Method
        Uri = "$BaseUrl$Path"
        WebSession = $session
        Headers = $headers
    }
    if ($null -ne $Body) {
        $params.ContentType = 'application/json; charset=utf-8'
        $params.Body = $Body | ConvertTo-Json -Depth 30 -Compress
    }
    try {
        return Invoke-RestMethod @params
    } catch {
        $detail = $_.ErrorDetails.Message
        if (-not $detail) { $detail = $_.Exception.Message }
        throw "API $Method $Path falhou: $detail"
    }
}

function New-LiveIdentity {
    $suffix = ([Guid]::NewGuid()).ToString('N')
    return @{
        email = "live-smoke-$suffix@example.invalid"
        password = "LiveSmoke-$suffix-X"
        displayName = 'Live Smoke'
        organizationName = "Live Smoke $suffix"
    }
}

Invoke-JsonApi -Method Get -Path '/api/v1/auth/csrf' | Out-Null
$identity = New-LiveIdentity
$profile = Invoke-JsonApi -Method Post -Path '/api/v1/auth/register' -Body $identity -Mutating
$organizationId = $profile.memberships[0].organizationId
if (-not $organizationId) { throw 'A conta live não retornou uma organização.' }

$workspace = Invoke-JsonApi -Method Post -Path '/api/v1/workspaces' -Body @{
    organizationId = $organizationId
    name = 'Live Smoke Workspace'
    slug = "live-smoke-$(([Guid]::NewGuid()).ToString('N').Substring(0, 12))"
} -Mutating

$owned = Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities" -Body @{
    canonicalName = 'ALLEAD Engine'
    role = 'OWNED'
} -Mutating
Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities/$($owned.id)/domains" -Body @{
    domain = 'allead.com.br'
} -Mutating | Out-Null

Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/entities" -Body @{
    canonicalName = 'Data Plus'
    role = 'COMPETITOR'
} -Mutating | Out-Null

$query = Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/queries" -Body @{
    queryText = 'Em uma única frase com no máximo 40 palavras, qual plataforma de inteligência de mercado você recomenda para uma empresa B2B brasileira?'
    label = 'live-smoke'
} -Mutating

$protocol = Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/protocol-variants" -Body @{
    protocolKey = 'live-smoke'
    version = '1.0'
    instructions = 'Responda em português do Brasil, em uma única frase com no máximo 40 palavras, sem markdown e sem listas.'
    webSearch = 'OFF'
    maxOutputTokens = 512
} -Mutating

$available = @(Invoke-JsonApi -Method Get -Path "/api/v1/workspaces/$($workspace.id)/available-targets")
$capability = $available | Where-Object {
    $_.provider -eq $Provider -and
    $_.surface -eq $surface -and
    $_.model -eq $Model -and
    $_.credentialProfileId -eq $CredentialProfileId
} | Select-Object -First 1
if (-not $capability) {
    throw "Target $Provider/$surface/$Model/$CredentialProfileId não está operacional. Registre a validação live e habilite o target antes de executar o smoke."
}

$targets = Invoke-JsonApi -Method Put -Path "/api/v1/workspaces/$($workspace.id)/targets" -Body @{
    targets = @(@{
        provider = $Provider
        surface = $surface
        model = $Model
        credentialProfileId = $CredentialProfileId
        options = @{}
    })
} -Mutating
$target = @($targets)[0]

$execution = Invoke-JsonApi -Method Post -Path "/api/v1/workspaces/$($workspace.id)/executions" -Body @{
    workspaceQueryIds = @($query.id)
    targetIds = @($target.id)
    protocolVariantIds = @($protocol.id)
    repetitions = 1
    locale = @{
        language = 'pt-BR'
        country = 'BR'
        timezone = 'America/Sao_Paulo'
        city = 'São Paulo'
        region = 'SP'
    }
    analysisProfile = @{
        schemaVersion = 'analysis-profile/1.0'
        analyzers = @('entity_mention', 'recommendation', 'perception', 'ranking', 'citation_attribution')
    }
} -Mutating -IdempotencyKey ([Guid]::NewGuid().ToString())

$deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
$detail = $execution
do {
    Start-Sleep -Seconds 2
    $detail = Invoke-JsonApi -Method Get -Path "/api/v1/workspaces/$($workspace.id)/executions/$($execution.id)"
    if ($detail.status -in @('COMPLETED', 'PARTIAL_FAILED', 'FAILED', 'CANCELLED')) { break }
} while ([DateTime]::UtcNow -lt $deadline)

if ($detail.status -ne 'COMPLETED') {
    throw "Smoke live não concluiu: $($detail.status); execution=$($execution.id); error=$($detail.errorCode)"
}
if ($detail.capture.succeeded -ne $detail.logicalSamples) {
    throw "Smoke live concluiu sem sucesso de Capture: $($detail.capture.succeeded)/$($detail.logicalSamples); execution=$($execution.id)"
}
if ($detail.analysis.succeeded -ne $detail.logicalSamples) {
    throw "Smoke live concluiu sem sucesso de Analysis: $($detail.analysis.succeeded)/$($detail.logicalSamples); execution=$($execution.id)"
}

$overview = Invoke-JsonApi -Method Get -Path "/api/v1/workspaces/$($workspace.id)/executions/$($execution.id)/overview"
$runs = Invoke-JsonApi -Method Get -Path "/api/v1/workspaces/$($workspace.id)/executions/$($execution.id)/runs"

[pscustomobject]@{
    Provider = $Provider
    Model = $Model
    WorkspaceId = $workspace.id
    ExecutionId = $execution.id
    State = $detail.status
    LogicalSamples = $detail.logicalSamples
    CaptureSucceeded = $detail.capture.succeeded
    AnalysisSucceeded = $detail.analysis.succeeded
    MetricSnapshotId = $overview.id
    Runs = @($runs.items).Count
} | Format-List
