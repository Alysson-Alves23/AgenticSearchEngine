[CmdletBinding()]
param(
    [switch]$SkipDocker,
    [string]$AdminDatabaseUrl,
    [string]$RuntimeDatabaseUrl,
    [string]$PsqlPath
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Set-Location $repoRoot

function Import-LocalEnvironment {
    if (-not (Test-Path -LiteralPath '.env')) { return }
    foreach ($line in Get-Content -LiteralPath '.env') {
        if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$' -and -not (Test-Path "env:$($Matches[1])")) {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
        }
    }
}

function Require-SafeIdentifier([string]$Name, [string]$Value) {
    if ($Value -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') {
        throw "$Name must be a simple PostgreSQL identifier"
    }
}

function Require-SafeLocalSecret([string]$Name, [string]$Value) {
    if ($Value -notmatch '^[a-zA-Z0-9_.-]+$') {
        throw "$Name may contain only letters, digits, dot, underscore, and dash"
    }
}

Import-LocalEnvironment

$composeFile = 'infra/docker-compose.yml'
$dbName = if ($env:DB_NAME) { $env:DB_NAME } else { 'agent_visibility' }
$dbUser = if ($env:DB_USERNAME) { $env:DB_USERNAME } else { 'capture' }
$dbPassword = if ($env:DB_PASSWORD) { $env:DB_PASSWORD } else { 'capture_local' }
$dbPort = if ($env:DB_PORT) { $env:DB_PORT } else { '5435' }
$testDbName = if ($env:ANALYSIS_TEST_DB_NAME) {
    $env:ANALYSIS_TEST_DB_NAME
} else {
    "${dbName}_analysis_test"
}
$runtimeUser = if ($env:ANALYSIS_RUNTIME_USER) {
    $env:ANALYSIS_RUNTIME_USER
} else {
    'analysis_runtime'
}
$runtimePassword = if ($env:ANALYSIS_RUNTIME_PASSWORD) {
    $env:ANALYSIS_RUNTIME_PASSWORD
} else {
    'analysis_runtime_local'
}

Require-SafeIdentifier 'DB_USERNAME' $dbUser
Require-SafeIdentifier 'ANALYSIS_TEST_DB_NAME' $testDbName
Require-SafeIdentifier 'ANALYSIS_RUNTIME_USER' $runtimeUser
Require-SafeLocalSecret 'ANALYSIS_RUNTIME_PASSWORD' $runtimePassword
if (-not $testDbName.EndsWith('_analysis_test')) {
    throw 'ANALYSIS_TEST_DB_NAME must end with _analysis_test'
}

$useDockerPsql = -not $SkipDocker
if ($useDockerPsql) {
    & docker compose --env-file .env -f $composeFile up -d --wait postgres
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL Compose service did not start' }
} elseif (-not $PsqlPath -or -not (Test-Path -LiteralPath $PsqlPath)) {
    throw 'When -SkipDocker is used, provide an existing -PsqlPath'
}

function Invoke-PsqlCommand(
    [string]$Database,
    [string]$Dsn,
    [string]$Command
) {
    if ($useDockerPsql) {
        & docker compose --env-file .env -f $composeFile exec -T postgres `
            psql -v ON_ERROR_STOP=1 -U $dbUser -d $Database -c $Command
    } else {
        & $PsqlPath $Dsn -v ON_ERROR_STOP=1 -c $Command
    }
    if ($LASTEXITCODE -ne 0) { throw 'psql command failed' }
}

function Invoke-PsqlFile(
    [string]$Database,
    [string]$Dsn,
    [string]$File
) {
    if ($useDockerPsql) {
        Get-Content -LiteralPath $File -Raw |
            & docker compose --env-file .env -f $composeFile exec -T postgres `
                psql -v ON_ERROR_STOP=1 -U $dbUser -d $Database
    } else {
        & $PsqlPath $Dsn -v ON_ERROR_STOP=1 -f $File
    }
    if ($LASTEXITCODE -ne 0) { throw "psql file failed: $File" }
}

if ($useDockerPsql) {
    $clusterAdminDsn = "postgresql://${dbUser}:$([uri]::EscapeDataString($dbPassword))@127.0.0.1:${dbPort}/${dbName}"
    Invoke-PsqlCommand $dbName $clusterAdminDsn `
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${testDbName}' AND pid <> pg_backend_pid()"
    Invoke-PsqlCommand $dbName $clusterAdminDsn "DROP DATABASE IF EXISTS ${testDbName}"
    Invoke-PsqlCommand $dbName $clusterAdminDsn "CREATE DATABASE ${testDbName}"
    $AdminDatabaseUrl = "postgresql://${dbUser}:$([uri]::EscapeDataString($dbPassword))@127.0.0.1:${dbPort}/${testDbName}"
    $RuntimeDatabaseUrl = "postgresql://${runtimeUser}:$([uri]::EscapeDataString($runtimePassword))@127.0.0.1:${dbPort}/${testDbName}"
} elseif (-not $AdminDatabaseUrl -or -not $RuntimeDatabaseUrl) {
    throw 'When -SkipDocker is used, provide -AdminDatabaseUrl and -RuntimeDatabaseUrl'
}

$captureExistsCommand = "SELECT to_regclass('public.probe_runs') IS NOT NULL"
if ($useDockerPsql) {
    Invoke-PsqlFile $testDbName $AdminDatabaseUrl `
        'capture/src/main/resources/db/migration/V1__capture_schema.sql'
} else {
    $captureExists = & $PsqlPath $AdminDatabaseUrl -tAc $captureExistsCommand
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Capture schema' }
    if ($captureExists.Trim() -ne 't') {
        Invoke-PsqlFile $testDbName $AdminDatabaseUrl `
            'capture/src/main/resources/db/migration/V1__capture_schema.sql'
    }
}
Invoke-PsqlFile $testDbName $AdminDatabaseUrl `
    'capture/src/main/resources/db/migration/V2__gemini_catalog.sql'

$env:ANALYSIS_DATABASE_URL = $AdminDatabaseUrl
& 'analysis/.venv/Scripts/alembic.exe' -c 'analysis/alembic.ini' upgrade head
if ($LASTEXITCODE -ne 0) { throw 'Alembic upgrade failed' }

$roleSql = @"
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', '${runtimeUser}', '${runtimePassword}')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${runtimeUser}') \gexec
SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', '${runtimeUser}', '${runtimePassword}') \gexec
"@
if ($useDockerPsql) {
    $roleSql |
        & docker compose --env-file .env -f $composeFile exec -T postgres `
            psql -v ON_ERROR_STOP=1 -U $dbUser -d $testDbName
    if ($LASTEXITCODE -ne 0) { throw 'Could not configure runtime role' }
} else {
    $roleSql | & $PsqlPath $AdminDatabaseUrl -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw 'Could not configure runtime role' }
}

if ($runtimeUser -ne 'analysis_runtime') {
    throw 'permissions.sql currently targets the analysis_runtime role'
}
Invoke-PsqlFile $testDbName $AdminDatabaseUrl 'analysis/sql/permissions.sql'
Invoke-PsqlFile $testDbName $AdminDatabaseUrl `
    'analysis/tests/fixtures/capture_runs.sql'

$expectedHead = (& 'analysis/.venv/Scripts/alembic.exe' `
    -c 'analysis/alembic.ini' heads --resolve-dependencies |
    Select-Object -First 1).Split(' ')[0].Trim()
if ($LASTEXITCODE -ne 0 -or -not $expectedHead) {
    throw 'Could not resolve the expected Alembic head'
}

$head = if ($useDockerPsql) {
    & docker compose --env-file .env -f $composeFile exec -T postgres `
        psql -U $dbUser -d $testDbName -tAc `
        "SELECT version_num FROM analysis.alembic_version"
} else {
    & $PsqlPath $AdminDatabaseUrl -tAc `
        "SELECT version_num FROM analysis.alembic_version"
}
if ($LASTEXITCODE -ne 0 -or $head.Trim() -ne $expectedHead) {
    throw "Unexpected Alembic head: $($head.Trim())"
}

$env:ANALYSIS_TEST_DATABASE_URL = $RuntimeDatabaseUrl
& 'analysis/.venv/Scripts/python.exe' -m pytest -q -rs 'analysis/tests'
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL integration tests failed' }

Write-Host "PostgreSQL operational gate passed at Alembic head $expectedHead."
