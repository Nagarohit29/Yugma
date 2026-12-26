# Run locally in PowerShell 7. Values stay in the signed-in user's encrypted settings.
[CmdletBinding()]
param([string]$GoogleClientFile, [switch]$Smtp)
$ErrorActionPreference = "Stop"
$directory = Join-Path $env:LOCALAPPDATA "Yugma"
New-Item -ItemType Directory -Force -Path $directory | Out-Null

function Save-YugmaValue([string]$Name, [securestring]$Value) {
    if ($Value.Length -lt 1) { throw "Missing $Name" }
    $Value | ConvertFrom-SecureString | Set-Content -LiteralPath (Join-Path $directory "$Name.dpapi")
}

function Save-YugmaSetting([string]$Name, [string]$Value) {
    Save-YugmaValue $Name (ConvertTo-SecureString -String $Value -AsPlainText -Force)
}

if (-not $GoogleClientFile -and -not $Smtp) {
    throw "Choose -GoogleClientFile with the downloaded web client JSON path or -Smtp."
}
if ($GoogleClientFile) {
    try { $client = (Get-Content -Raw -LiteralPath $GoogleClientFile | ConvertFrom-Json).web }
    catch { throw "Could not read a Google web client JSON file." }
    if (-not $client.client_id -or -not $client.client_secret) { throw "Use a Google Web application OAuth client." }
    if ($client.redirect_uris -cnotcontains "http://localhost:3000/api/google/callback") {
        throw "Register http://localhost:3000/api/google/callback and download a fresh client JSON."
    }
    Save-YugmaSetting GOOGLE_CLIENT_ID $client.client_id
    Save-YugmaSetting GOOGLE_CLIENT_SECRET $client.client_secret
}
if ($Smtp) {
    $server = (Read-Host "Outgoing SMTP server for TLS on port 465").Trim()
    $username = (Read-Host "SMTP username").Trim()
    $sender = (Read-Host "Verified sender email").Trim()
    if (-not $server -or -not $username -or -not [System.Net.Mail.MailAddress]::TryCreate($sender,[ref]$null)) {
        throw "Enter a valid server, username and sender address."
    }
    $password = Read-Host "SMTP app password" -AsSecureString
    Save-YugmaValue SMTP_PASSWORD $password
    Save-YugmaSetting SMTP_HOST $server
    Save-YugmaSetting SMTP_USER $username
    Save-YugmaSetting SMTP_FROM $sender
}
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    & ./scripts/local.ps1 up -d --wait --no-deps --no-build api
    if ($LASTEXITCODE) { throw "Could not restart the API. Check Docker Desktop." }
    Invoke-RestMethod -Uri http://localhost:3000/api/options | Select-Object google, mail
} finally { Pop-Location }
