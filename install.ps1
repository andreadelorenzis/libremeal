# LibreMeal installer for Windows (PowerShell). Docker Desktop is the only requirement.
#
#   irm https://andreadelorenzis.github.io/libremeal/install.ps1 | iex
#
# Creates %USERPROFILE%\libremeal (or $env:LIBREMEAL_DIR) with docker-compose.yml and .env, generates the access
# token, asks for an optional Gemini key ($env:GEMINI_API_KEY skips the question), picks a free port, starts the
# container and prints the address.
# Run it again to update: your .env and data are kept.
# everything runs in a scriptblock: with irm | iex an exit would close the PowerShell window
& {
    # native commands (docker) write progress and warnings to stderr: Windows PowerShell 5.1 would turn them into
    # errors with "Stop", so failures are checked through $LASTEXITCODE and cmdlets get -ErrorAction Stop
    $ErrorActionPreference = "Continue"

    $Dir = if ($env:LIBREMEAL_DIR) { $env:LIBREMEAL_DIR } else { Join-Path $env:USERPROFILE "libremeal" }
    $Raw = if ($env:LIBREMEAL_RAW) { $env:LIBREMEAL_RAW } else { "https://raw.githubusercontent.com/andreadelorenzis/libremeal/main" }

    function Write-Step($text) { Write-Host "==> " -ForegroundColor Green -NoNewline; Write-Host $text }
    function Stop-Install($text) { throw "LibreMeal install stopped: $text" }

    Write-Host "LibreMeal" -NoNewline -ForegroundColor White; Write-Host " - self-hosted food tracker" -ForegroundColor DarkGray
    Write-Host ""

    # 1. Docker
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Stop-Install "Docker Desktop is not installed: https://docs.docker.com/desktop/setup/install/windows-install/`n  Then run this command again."
    }
    cmd /c "docker info >nul 2>&1"
    if ($LASTEXITCODE -ne 0) { Stop-Install "Docker is installed but not running: start Docker Desktop and run this command again." }
    cmd /c "docker compose version >nul 2>&1"
    if ($LASTEXITCODE -ne 0) { Stop-Install "Docker Compose is missing: update Docker Desktop." }

    # 2. folder and files
    Write-Step "Installing in $Dir"
    New-Item -ItemType Directory -Force (Join-Path $Dir "data") -ErrorAction Stop | Out-Null
    Set-Location $Dir -ErrorAction Stop
    function Get-RemoteFile($name, $target) {
        try { Invoke-WebRequest -UseBasicParsing "$Raw/$name" -OutFile $target -ErrorAction Stop }
        catch { Stop-Install "could not download $Raw/$name" }
    }
    Get-RemoteFile "docker-compose.yml" "docker-compose.yml"

    function Set-EnvValue($key, $value) {
        $lines = Get-Content ".env" | ForEach-Object { if ($_ -match "^$key=") { "$key=$value" } else { $_ } }
        [IO.File]::WriteAllLines((Join-Path $Dir ".env"), $lines)       # UTF-8 without BOM, as Docker expects
    }
    function Test-PortFree($port) {
        $client = New-Object Net.Sockets.TcpClient
        try { $client.Connect("127.0.0.1", $port); $client.Close(); return $false } catch { return $true }
    }
    function Get-IanaTimeZone {
        $id = (Get-TimeZone).Id
        try { $iana = $null; if ([TimeZoneInfo]::TryConvertWindowsIdToIanaId($id, [ref]$iana)) { return $iana } } catch {}
        $map = @{ "W. Europe Standard Time" = "Europe/Rome"; "GMT Standard Time" = "Europe/London"; "Romance Standard Time" = "Europe/Paris";
                  "Central Europe Standard Time" = "Europe/Budapest"; "Eastern Standard Time" = "America/New_York";
                  "Central Standard Time" = "America/Chicago"; "Pacific Standard Time" = "America/Los_Angeles"; "UTC" = "UTC" }
        if ($map.ContainsKey($id)) { return $map[$id] }
        return "UTC"
    }

    if (Test-Path ".env") {
        Write-Step "Keeping your settings in .env"
        $line = Select-String -Path ".env" -Pattern "^HOST_PORT=(\d+)" | Select-Object -First 1
        $Port = if ($line) { [int]$line.Matches[0].Groups[1].Value } else { 8080 }
    } else {
        Get-RemoteFile ".env.example" ".env"
        $bytes = New-Object byte[] 24
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        Set-EnvValue "APP_TOKEN" (($bytes | ForEach-Object { $_.ToString("x2") }) -join "")
        Set-EnvValue "TZ" (Get-IanaTimeZone)
        $Port = 8080
        while (-not (Test-PortFree $Port)) { $Port++ }
        Set-EnvValue "HOST_PORT" $Port
        if ((Get-Culture).TwoLetterISOLanguageName -eq "it") { Set-EnvValue "DEFAULT_LANGUAGE" "it" }
        # the key: from $env:GEMINI_API_KEY (unattended installs), else asked; no console to ask from = add it later
        $key = $env:GEMINI_API_KEY
        if (-not $key) {
            Write-Host ""
            Write-Host "LibreMeal analyzes meals with an AI model. Gemini has a free tier:"
            Write-Host "  get a key at https://aistudio.google.com/apikey (or press Enter and add it later in $Dir\.env)"
            try { $key = Read-Host "Gemini API key" } catch { $key = "" }
            Write-Host ""
        }
        if ($key) { Set-EnvValue "GEMINI_API_KEY" $key.Trim() }
    }

    # 3. start
    Write-Step "Downloading the image"
    cmd /c "docker compose pull 2>&1"        # through cmd: plain output instead of red stderr records
    if ($LASTEXITCODE -ne 0) { Stop-Install "could not download the image." }
    Write-Step "Starting LibreMeal"
    cmd /c "docker compose up -d 2>&1"
    if ($LASTEXITCODE -ne 0) { Stop-Install "could not start the container." }

    Write-Step "Waiting for the server"
    for ($i = 0; $i -lt 90; $i++) {
        try {
            Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Port/api/health" -TimeoutSec 2 -ErrorAction Stop | Out-Null
            $token = ((Select-String -Path ".env" -Pattern "^APP_TOKEN=(.*)").Matches[0].Groups[1].Value)
            Write-Host ""
            Write-Host "LibreMeal is running." -ForegroundColor Green
            Write-Host "  Open:   http://localhost:$Port"
            Write-Host "  Token:  $token  (not needed on your home network; see NO_TOKEN_ON_LAN in .env)"
            Write-Host ""
            Write-Host "The food database (about 1.2 GB) downloads in the background on first start: AI analysis turns on when it is ready." -ForegroundColor DarkGray
            Write-Host "Settings: $Dir\.env  -  Update: run this command again  -  Logs: cd $Dir; docker compose logs -f" -ForegroundColor DarkGray
            return
        } catch { Start-Sleep -Seconds 2 }
    }
    Stop-Install "the server did not answer within 3 minutes. Check the logs: cd $Dir; docker compose logs"
}
