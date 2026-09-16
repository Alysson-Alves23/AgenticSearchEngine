[CmdletBinding()]
param(
    [ValidateSet('backup', 'restore-test', 'verify')]
    [string]$Mode = 'verify',
    [string]$BackupPath,
    [string]$RestoreDatabase,
    [switch]$KeepRestoreDatabase
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$composeFile = Join-Path $repoRoot 'infra/docker-compose.yml'
$envFile = Join-Path $repoRoot '.env'
$composeArgs = @('compose', '--env-file', $envFile, '-f', $composeFile)
$dbName = if ($env:DB_NAME) { $env:DB_NAME } else { 'agent_visibility' }
$dbUser = if ($env:DB_USERNAME) { $env:DB_USERNAME } else { 'capture' }

function Assert-Identifier([string]$Value, [string]$Name) {
    if ($Value -notmatch '^[A-Za-z_][A-Za-z0-9_]{0,62}$') {
        throw "$Name must be a PostgreSQL identifier containing only letters, numbers, and underscores."
    }
}

Assert-Identifier $dbName 'DB_NAME'
Assert-Identifier $dbUser 'DB_USERNAME'

function Invoke-Compose {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    & docker @composeArgs @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
}

function Invoke-ComposeOutput {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    $output = & docker @composeArgs @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($Arguments -join ' ') failed with exit code $LASTEXITCODE"
    }
    return @($output)
}

function Invoke-Psql {
    param([string]$Database, [string]$Sql)
    return @(Invoke-ComposeOutput exec -T postgres psql --no-psqlrc --set=ON_ERROR_STOP=1 --username=$dbUser --dbname=$Database --tuples-only --no-align --command=$Sql |
        ForEach-Object { $_.ToString().Trim() } |
        Where-Object { $_ -ne '' })
}

function Quote-Identifier([string]$Value) {
    return '"' + $Value.Replace('"', '""') + '"'
}

function Get-TableCounts([string]$Database) {
    $tableLines = Invoke-Psql $Database @"
SELECT table_schema || '|' || table_name
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
  AND table_schema IN ('app', 'public', 'analysis')
ORDER BY table_schema, table_name;
"@
    $counts = [System.Collections.Generic.List[string]]::new()
    foreach ($line in $tableLines) {
        $parts = $line -split '\|', 2
        if ($parts.Count -ne 2) { throw "Unexpected table listing output: $line" }
        $schema = Quote-Identifier $parts[0]
        $table = Quote-Identifier $parts[1]
        $count = (Invoke-Psql $Database "SELECT count(*) FROM $schema.$table" | Select-Object -Last 1).Trim()
        $counts.Add("$($parts[0]).$($parts[1])=$count")
    }
    return @($counts)
}

function Get-IntegrityFingerprints([string]$Database) {
    return @(Invoke-Psql $Database @"
SELECT 'probe_runs=' || md5(coalesce(string_agg(id::text || ':' || record_sha256, '|' ORDER BY id::text), ''))
FROM public.probe_runs
UNION ALL
SELECT 'executions=' || md5(coalesce(string_agg(id::text || ':' || configuration_sha256, '|' ORDER BY id::text), ''))
FROM app.executions;
"@)
}

function New-Backup([string]$Destination) {
    $resolved = [System.IO.Path]::GetFullPath($Destination)
    $directory = Split-Path -Parent $resolved
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    $remoteName = "allead-backup-$([Guid]::NewGuid().ToString('N')).dump"
    try {
        Invoke-Compose up -d postgres --wait
        Invoke-Compose exec -T postgres pg_dump --username=$dbUser --dbname=$dbName --format=custom --no-owner --no-privileges --file="/tmp/$remoteName"
        Invoke-Compose cp "postgres:/tmp/$remoteName" $resolved
    } finally {
        Invoke-Compose exec -T postgres rm -f "/tmp/$remoteName" 2>$null
    }
    $file = Get-Item -LiteralPath $resolved
    if ($file.Length -le 0) { throw "Backup file is empty: $resolved" }
    return $resolved
}

function New-RestoreDatabaseName {
    if ($RestoreDatabase) { return $RestoreDatabase }
    return "agent_visibility_restore_$([DateTime]::UtcNow.ToString('yyyyMMddHHmmss'))"
}

function Restore-Backup([string]$Source, [string]$Database) {
    Assert-Identifier $Database 'RestoreDatabase'
    if ($Database -eq $dbName) { throw 'RestoreDatabase must not be the source database.' }
    $exists = (Invoke-Psql 'postgres' "SELECT 1 FROM pg_database WHERE datname = '$Database'").Count -gt 0
    if ($exists) { throw "Restore database already exists: $Database" }
    $remoteName = "allead-restore-$([Guid]::NewGuid().ToString('N')).dump"
    try {
        Invoke-Psql 'postgres' ('CREATE DATABASE ' + (Quote-Identifier $Database)) | Out-Null
        Invoke-Compose cp ([System.IO.Path]::GetFullPath($Source)) "postgres:/tmp/$remoteName"
        Invoke-Compose exec -T postgres pg_restore --no-owner --no-privileges --exit-on-error --username=$dbUser --dbname=$Database "/tmp/$remoteName"
    } catch {
        try { Invoke-Psql 'postgres' ('DROP DATABASE IF EXISTS ' + (Quote-Identifier $Database) + ' WITH (FORCE)') | Out-Null } catch {}
        throw
    } finally {
        Invoke-Compose exec -T postgres rm -f "/tmp/$remoteName" 2>$null
    }
}

function Test-RestoreImmutability([string]$Database) {
    Invoke-Psql $Database @"
DO `$`$
DECLARE
  rejected boolean := false;
BEGIN
  IF EXISTS (SELECT 1 FROM public.probe_runs) THEN
    BEGIN
      UPDATE public.probe_runs
      SET outcome = outcome
      WHERE id = (SELECT id FROM public.probe_runs ORDER BY id LIMIT 1);
      RAISE EXCEPTION 'restore immutability check did not reject probe_runs';
    EXCEPTION WHEN check_violation THEN
      IF SQLERRM <> 'Historical evidence is append-only' THEN RAISE; END IF;
      rejected := true;
    END;
  END IF;
  IF NOT rejected AND EXISTS (SELECT 1 FROM app.usage_ledger) THEN
    BEGIN
      UPDATE app.usage_ledger
      SET usage = usage
      WHERE id = (SELECT id FROM app.usage_ledger ORDER BY id LIMIT 1);
      RAISE EXCEPTION 'restore immutability check did not reject usage_ledger';
    EXCEPTION WHEN check_violation THEN
      IF SQLERRM <> 'Application history is append-only' THEN RAISE; END IF;
      rejected := true;
    END;
  END IF;
  IF NOT rejected THEN
    RAISE EXCEPTION 'No historical rows were available for the immutability check';
  END IF;
END
`$`$;
"@
}

if (-not $BackupPath) {
    $BackupPath = Join-Path $repoRoot ('.tmp/backups/agent-visibility-' + [DateTime]::UtcNow.ToString('yyyyMMddHHmmss') + '.dump')
}

$backupResolved = $null
$restoreDb = $null
try {
    if ($Mode -in @('backup', 'verify')) {
        $backupResolved = New-Backup $BackupPath
        Write-Output "backup_path=$backupResolved"
    } else {
        $backupResolved = [System.IO.Path]::GetFullPath($BackupPath)
        if (-not (Test-Path -LiteralPath $backupResolved -PathType Leaf)) {
            throw "Backup file not found: $backupResolved"
        }
    }

    if ($Mode -in @('restore-test', 'verify')) {
        Invoke-Compose up -d postgres --wait
        $restoreDb = New-RestoreDatabaseName
        $sourceCounts = @(Get-TableCounts $dbName)
        $sourceFingerprints = @(Get-IntegrityFingerprints $dbName)
        Restore-Backup $backupResolved $restoreDb
        $restoredCounts = @(Get-TableCounts $restoreDb)
        $restoredFingerprints = @(Get-IntegrityFingerprints $restoreDb)
        if (Compare-Object -ReferenceObject $sourceCounts -DifferenceObject $restoredCounts) {
            throw "Restored table counts differ from source.`nSource: $($sourceCounts -join ', ')`nRestored: $($restoredCounts -join ', ')"
        }
        if (Compare-Object -ReferenceObject $sourceFingerprints -DifferenceObject $restoredFingerprints) {
            throw "Restored integrity fingerprints differ from source."
        }
        Test-RestoreImmutability $restoreDb
        [pscustomobject]@{
            mode = $Mode
            source_database = $dbName
            restore_database = $restoreDb
            table_count_rows = $restoredCounts.Count
            fingerprints = $restoredFingerprints
            immutability = 'PASS'
            status = 'PASS'
        } | ConvertTo-Json -Depth 5
    }
} finally {
    if ($restoreDb -and -not $KeepRestoreDatabase) {
        Invoke-Psql 'postgres' ('DROP DATABASE IF EXISTS ' + (Quote-Identifier $restoreDb) + ' WITH (FORCE)') | Out-Null
    }
}
