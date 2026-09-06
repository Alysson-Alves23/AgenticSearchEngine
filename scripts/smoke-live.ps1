param(
    [string]$BaseUrl = 'http://127.0.0.1:8085',
    [ValidateSet('openai', 'gemini')][string]$Provider = 'openai',
    [string]$Model,
    [string]$CredentialProfileId
)
$ErrorActionPreference = 'Stop'
if (-not $Model) { $Model = if ($Provider -eq 'gemini') { $env:GEMINI_MODEL } else { $env:OPENAI_MODEL } }
if (-not $Model) { throw 'Use -Model ou defina OPENAI_MODEL/GEMINI_MODEL. Este script faz uma chamada real que pode gerar cobrança.' }
$surface = if ($Provider -eq 'gemini') { 'generate-content' } else { 'responses-api' }
if (-not $CredentialProfileId) { $CredentialProfileId = if ($Provider -eq 'gemini') { 'gemini' } else { 'default' } }
function Send-Json([string]$Path, $Body, $Headers = @{}) {
    Invoke-RestMethod -Method Post -Uri "$BaseUrl$Path" -ContentType 'application/json; charset=utf-8' -Headers $Headers -Body ($Body | ConvertTo-Json -Depth 20)
}
$existing = @(Invoke-RestMethod "$BaseUrl/api/v1/catalog/models") | Where-Object { $_.provider -eq $Provider -and $_.surface -eq $surface -and $_.id -eq $Model }
if (-not $existing) {
    Send-Json '/api/v1/catalog/models' @{ provider=$Provider; surface=$surface; id=$Model; active=$true; webSearchSupported=$false } | Out-Null
}
$revision = Send-Json '/api/v1/queries' @{ queryText='Responda apenas: teste de captura concluído.' }
$probe = Send-Json '/api/v1/probes' @{
    queryRevisionId=$revision.id
    targets=@(@{ provider=$Provider; surface=$surface; model=$Model; credentialProfileId=$CredentialProfileId })
    repetitions=1
    protocol=@{ id='capture-smoke'; version='1.0'; webSearch='OFF'; maxOutputTokens=512 }
    locale=@{ language='pt-BR'; country='BR'; timezone='America/Sao_Paulo' }
} @{ 'Idempotency-Key'=[Guid]::NewGuid().ToString() }
$jobId = $probe.jobIds[0]
$deadline = [DateTime]::UtcNow.AddMinutes(10)
do {
    $job = Invoke-RestMethod "$BaseUrl/api/v1/jobs/$jobId"
    if ($job.state -in @('COMPLETED','FAILED','CANCELLED')) { break }
    Start-Sleep -Seconds 1
} while ([DateTime]::UtcNow -lt $deadline)
$runs = @(Invoke-RestMethod "$BaseUrl/api/v1/runs?jobId=$jobId")
[pscustomobject]@{ ProbeId=$probe.id; JobId=$jobId; State=$job.state; Runs=$runs.Count } | Format-List
if ($job.state -ne 'COMPLETED') { throw "Smoke real não concluiu: $($job.state). Consulte /api/v1/runs?jobId=$jobId" }
