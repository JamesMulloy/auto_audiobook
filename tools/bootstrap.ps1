#Requires -Version 5.1
[CmdletBinding()]
param(
    [switch]$SkipVoices,
    [switch]$Qwen
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $env:LOCALAPPDATA "AutoAudiobook\bin"
$nodeFolder = Join-Path $runtime "node"
$python = Join-Path $project ".venv\Scripts\python.exe"
$previousPath = $env:Path

function Assert-ToolSuccess([string]$Task) {
    if ($LASTEXITCODE -ne 0) { throw "$Task failed (exit code $LASTEXITCODE)." }
}

function Find-Application([string]$Name) {
    $app = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($app) { return $app.Source }
}

function Install-PortableTool([string]$Name, [string]$Url, [string]$Sha256) {
    Write-Host "Downloading $Name for this account..."
    $staging = Join-Path $runtime (".setup-" + [guid]::NewGuid().ToString("N"))
    $archive = Join-Path $staging "tools.zip"
    [void][System.IO.Directory]::CreateDirectory($staging)
    try {
        & curl.exe --fail --progress-bar --location --proto "=https" --proto-redir "=https" --retry 3 --connect-timeout 30 --speed-limit 1024 --speed-time 60 --output $archive $Url
        Assert-ToolSuccess "Downloading $Name"
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $Sha256) {
            throw "The $Name download failed its SHA-256 check. The archive was not installed."
        }
        & tar.exe -xf $archive -C $staging
        Assert-ToolSuccess "Extracting $Name"
        switch ($Name) {
            "uv" {
                Copy-Item -LiteralPath (Join-Path $staging "uv.exe") -Destination $runtime -Force
            }
            "Node.js" {
                $source = Join-Path $staging "node-v24.24.0-win-x64"
                [void][System.IO.Directory]::CreateDirectory($nodeFolder)
                Get-ChildItem -LiteralPath $source -Force |
                    Copy-Item -Destination $nodeFolder -Recurse -Force
            }
            "FFmpeg" {
                $source = Join-Path $staging "ffmpeg-9.1-essentials_build\bin"
                foreach ($tool in @("ffmpeg.exe", "ffprobe.exe")) {
                    Copy-Item -LiteralPath (Join-Path $source $tool) -Destination $runtime -Force
                }
            }
        }
    }
    finally {
        $actual = (Resolve-Path -LiteralPath $staging).ProviderPath
        $parent = (Resolve-Path -LiteralPath $runtime).ProviderPath
        if ((Split-Path -Parent $actual) -eq $parent -and $actual -eq $staging -and
            (Split-Path -Leaf $actual) -match '^\.setup-[a-f0-9]{32}$') {
            Remove-Item -LiteralPath $actual -Force -Recurse
        }
    }
}

function Test-NodeToolchain {
    $node = Find-Application "node.exe"
    if (-not $node -or -not (Find-Application "npm.cmd")) { return $false }
    $version = & $node -p "process.versions.node"
    return ($LASTEXITCODE -eq 0 -and [version]$version -ge [version]"22.12.0")
}

if ($SkipVoices -and $Qwen) { throw "Choose either -SkipVoices or -Qwen." }
if (-not [Environment]::Is64BitOperatingSystem) { throw "Setup requires 64-bit Windows." }

Push-Location -LiteralPath $project
try {
    [void][System.IO.Directory]::CreateDirectory($runtime)
    $env:Path = "$runtime;$nodeFolder;$previousPath"
    if (-not (Find-Application "uv.exe")) {
        Install-PortableTool "uv" "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip" "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
    }
    if (-not (Test-NodeToolchain)) {
        Install-PortableTool "Node.js" "https://nodejs.org/dist/v24.24.0/node-v24.24.0-win-x64.zip" "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc"
    }
    if (-not (Find-Application "ffmpeg.exe") -or -not (Find-Application "ffprobe.exe")) {
        Install-PortableTool "FFmpeg" "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip" "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
    }

    Write-Host "Setting up Python and the audiobook tools..."
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        & uv.exe venv --python 3.12 .venv
        Assert-ToolSuccess "Creating the Python environment"
    }
    & $python -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "The existing .venv uses a different Python. Move it aside and run setup again."
    }
    & uv.exe pip install --python $python -r requirements.txt
    Assert-ToolSuccess "Installing Python packages"

    Write-Host "Building the studio interface..."
    Push-Location -LiteralPath (Join-Path $project "ui")
    try {
        & npm.cmd ci --include=dev --no-audit --no-fund
        Assert-ToolSuccess "Installing interface dependencies"
        & npm.cmd run build
        Assert-ToolSuccess "Building the interface"
    }
    finally {
        Pop-Location
    }

    if (-not $SkipVoices) {
        Write-Host "Preparing local voices..."
        if ($Qwen) {
            & $python tools\setup_voices.py --mesmer --qwen
        }
        else {
            & $python tools\setup_voices.py --mesmer
        }
        Assert-ToolSuccess "Setting up voices"
    }
    Write-Host "Setup complete."
}
finally {
    $env:Path = $previousPath
    Pop-Location
}
