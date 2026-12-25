# Local development only. Keep random credentials encrypted by Windows outside the repo.
$ErrorActionPreference = "Stop"
$directory = Join-Path $env:LOCALAPPDATA "Yugma"
New-Item -ItemType Directory -Force -Path $directory | Out-Null
foreach ($name in "POSTGRES_PASSWORD", "ANALYTICS_PASSWORD", "APP_PASSWORD", "JWT_SECRET", "MCP_SECRET") {
    if (Test-Path "Env:$name") { continue }
    $file = Join-Path $directory "$name.dpapi"
    if (-not (Test-Path -LiteralPath $file)) {
        $random = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
        ConvertTo-SecureString $random -AsPlainText -Force | ConvertFrom-SecureString | Set-Content -LiteralPath $file
    }
    $value = Get-Content -LiteralPath $file | ConvertTo-SecureString
    Set-Item "Env:$name" ([System.Net.NetworkCredential]::new("", $value).Password)
}
docker compose @args
exit $LASTEXITCODE
