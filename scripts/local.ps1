# Local development only. Keep random credentials encrypted by Windows outside the repo.
$ErrorActionPreference = "Stop"
$directory = Join-Path $env:LOCALAPPDATA "Yugma"
New-Item -ItemType Directory -Force -Path $directory | Out-Null
$ca = Join-Path $directory "mysql-ca.pem"
$windowsDatabase = (Test-Path -LiteralPath $ca) -or ($args[0] -eq "setup-windows")
$optional = "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"
$required = "MYSQL_ROOT_PASSWORD", "ANALYTICS_PASSWORD", "APP_PASSWORD", "JWT_SECRET", "MCP_SECRET"
if ($windowsDatabase) { $required += "MYSQL_LOADER_PASSWORD" }
foreach ($name in ($required + $optional)) {
    if (Test-Path "Env:$name") { continue }
    $key = $name
    if ($windowsDatabase -and $name -in "ANALYTICS_PASSWORD", "APP_PASSWORD") { $key = "WINDOWS_$name" }
    $file = Join-Path $directory "$key.dpapi"
    if ($name -in $optional -and -not (Test-Path -LiteralPath $file)) { continue }
    if (-not (Test-Path -LiteralPath $file)) {
        $random = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
        ConvertTo-SecureString $random -AsPlainText -Force | ConvertFrom-SecureString | Set-Content -LiteralPath $file
    }
    $value = Get-Content -LiteralPath $file | ConvertTo-SecureString
    Set-Item "Env:$name" ([System.Net.NetworkCredential]::new("", $value).Password)
}
if ($args[0] -eq "setup-windows") {
    & ./.venv/Scripts/python.exe -m scripts.windows_mysql
    exit $LASTEXITCODE
}
if ($windowsDatabase) {
    $env:YUGMA_MYSQL_CA = $ca
    $env:COMPOSE_FILE = "docker-compose.yml;compose.windows.yml"
}
if ($args[0] -eq "migrate") {
    if (-not $windowsDatabase) { throw "Provision the Windows database first." }
    if ($args[1] -eq "--commit") {
        & ./.venv/Scripts/python.exe -m scripts.migrate_postgres --commit
    } else {
        & ./.venv/Scripts/python.exe -m scripts.migrate_postgres
    }
    exit $LASTEXITCODE
}
docker compose @args
exit $LASTEXITCODE
