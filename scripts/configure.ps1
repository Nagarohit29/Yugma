# Run locally in PowerShell 7. Values stay in the signed-in user's encrypted settings.
[CmdletBinding()]
param([string]$GoogleClientFile, [switch]$Smtp, [string]$GmailAddress)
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

function Read-YugmaGmailPassword {
    Write-Host "Open https://myaccount.google.com/apppasswords with the sender account."
    Write-Host "If Google asks for your Authenticator code, enter it on Google's page only."
    Write-Host "Name the app Yugma, select Create, then copy the app password. Spaces are OK."
    while ($true) {
        $inputPassword = Read-Host "Google app password (16 characters, Enter to cancel)" -AsSecureString
        if (!$inputPassword -or !$inputPassword.Length) { return }
        $code = [System.Net.NetworkCredential]::new("", $inputPassword).Password -replace '\s', ''
        if ($code.Length -eq 16) {
            return ConvertTo-SecureString -String $code -AsPlainText -Force
        }
        if ($code -match '^\d{6}$') {
            Write-Host "That looks like a one-time Authenticator code. Use it only when Google asks you to sign in."
        }
        Write-Host "Copy all 16 characters from https://myaccount.google.com/apppasswords and try again."
    }
}

if (-not $GoogleClientFile -and -not $Smtp -and -not $GmailAddress) {
    throw "Choose -GoogleClientFile, -GmailAddress or -Smtp."
}
if ($GmailAddress -and $Smtp) {
    throw "Choose -GmailAddress for Gmail or -Smtp for manual configuration."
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
if ($Smtp -or $GmailAddress) {
    if ($GmailAddress) {
        $server = "smtp.gmail.com"
        $username = $sender = $GmailAddress.Trim()
        Write-Host "Sending from $sender through smtp.gmail.com on port 465."
    } else {
        $server = (Read-Host "Outgoing SMTP server for TLS on port 465").Trim()
        $username = (Read-Host "SMTP username").Trim()
        $sender = (Read-Host "Verified sender email").Trim()
    }
    if (-not $server -or -not $username -or -not [System.Net.Mail.MailAddress]::TryCreate($sender,[ref]$null)) {
        throw "Enter a valid server, username and sender address."
    }
    if ($GmailAddress) {
        $password = Read-YugmaGmailPassword
        if (!$password) {
            Write-Host "Cancelled. SMTP settings are unchanged."
            exit 2
        }
    } else {
        $password = Read-Host "SMTP app password" -AsSecureString
    }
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
    if ($GmailAddress) {
        $check = @'
import os, smtplib, ssl, sys
if os.environ.get("SMTP_USER") != sys.argv[1] or os.environ.get("SMTP_HOST") != "smtp.gmail.com":
    sys.exit("The running API has different SMTP settings. Check environment overrides.")
try:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=10) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
except smtplib.SMTPAuthenticationError:
    sys.exit("Gmail rejected the login. Check the sender account and generate a fresh app password.")
except OSError:
    sys.exit("Could not connect to Gmail. Check internet access and TLS on port 465.")
print("Gmail login verified. No email was sent.")
'@
        & ./scripts/local.ps1 exec -T api python -c $check $sender
        if ($LASTEXITCODE) { throw "Settings saved but Gmail login is unverified. Run setup again." }
    }
} finally { Pop-Location }
