param(
    [ValidateSet("start", "stop", "status")]
    [string]$Action = "status"
)

$pgBin = "C:\Program Files\PostgreSQL\16\bin"
$pgData = Join-Path $PSScriptRoot "..\.pgdata"
$pgLog = Join-Path $pgData "postgres.log"

if (-not (Test-Path $pgBin)) {
    Write-Error "PostgreSQL 16 binaries not found at $pgBin"
    exit 1
}

switch ($Action) {
    "start" {
        if (-not (Test-Path (Join-Path $pgData "PG_VERSION"))) {
            & "$pgBin\initdb.exe" -D $pgData -U fw_dev -E UTF8 --locale=C -A trust
            Add-Content -Path (Join-Path $pgData "postgresql.conf") -Value "`nport = 55433`nlisten_addresses = '127.0.0.1'`n"
        }
        & "$pgBin\pg_ctl.exe" -D $pgData -l $pgLog start
        $exists = & "$pgBin\psql.exe" -h 127.0.0.1 -p 55433 -U fw_dev -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='finanzwaechter'"
        if ($exists -ne "1") {
            & "$pgBin\psql.exe" -h 127.0.0.1 -p 55433 -U fw_dev -d postgres -c "CREATE DATABASE finanzwaechter ENCODING 'UTF8';"
        }
    }
    "stop" {
        & "$pgBin\pg_ctl.exe" -D $pgData stop -m fast
    }
    "status" {
        & "$pgBin\pg_ctl.exe" -D $pgData status
    }
}
