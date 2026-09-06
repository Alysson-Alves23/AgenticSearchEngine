param([string]$JavaHome = $env:JAVA_HOME)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
if (-not $JavaHome) { throw 'Configure JAVA_HOME para um JDK 21 ou use -JavaHome.' }
$env:JAVA_HOME = $JavaHome
if (Test-Path -LiteralPath '.env') {
    foreach ($line in Get-Content -LiteralPath '.env') {
        if ($line -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
            [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
        }
    }
}
& .\mvnw.cmd -pl capture spring-boot:run
exit $LASTEXITCODE
