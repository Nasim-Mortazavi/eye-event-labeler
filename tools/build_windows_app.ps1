<#
.SYNOPSIS
Build the standalone Windows program: "Eye Event Labeler.exe" with everything
it needs, for a computer without Python.

.DESCRIPTION
PyInstaller (dependency group "package") collects the program into one folder.
That folder has thousands of files, so it is made in a work folder on the local
disk and never in the project folder, which may be on a synced drive. Only the
zip of it is put into the output folder.

.PARAMETER Output
Folder for the zip. Default: dist in the project folder.

.PARAMETER Work
Work folder; the program folder is in <Work>\dist. Default: a folder in the
temporary folder of the user.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File tools\build_windows_app.ps1
#>
param(
    [string]$Output,
    [string]$Work
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
if (-not $Output) { $Output = Join-Path $project "dist" }
if (-not $Work) { $Work = Join-Path $env:TEMP "eye-event-labeler-build" }
if (-not $env:UV_PROJECT_ENVIRONMENT) {
    # the Python environment lives on the local disk too (see the README)
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $env:USERPROFILE ".venvs\eye-event-labeler"
}

function Assert-Done([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)." }
}

Push-Location $project
try {
    New-Item -ItemType Directory -Force $Work, $Output | Out-Null
    $assets = Join-Path $Work "assets"

    Write-Host "Icon and version details ..."
    $described = uv run --group package python tools\windows_app_assets.py $assets
    Assert-Done "Writing the icon"
    $described = @($described)[-1]                       # "Eye Event Labeler 0.1.0"
    $version = $described.Substring($described.LastIndexOf(" ") + 1)
    $name = $described.Substring(0, $described.LastIndexOf(" "))

    Write-Host "Collecting $name $version (this takes a few minutes) ..."
    uv run --group package pyinstaller `
        --noconfirm --clean --log-level WARN `
        --windowed `
        --name $name `
        --icon (Join-Path $assets "app.ico") `
        --version-file (Join-Path $assets "version_info.txt") `
        --distpath (Join-Path $Work "dist") `
        --workpath (Join-Path $Work "build") `
        --specpath $Work `
        (Join-Path $project "tools\windows_app.py")
    Assert-Done "PyInstaller"

    $program = Join-Path $Work "dist\$name"
    # next to the program: the settings to start from, and the user guide with its pictures
    Copy-Item (Join-Path $project "eyelabel.example.toml") $program
    Copy-Item (Join-Path $project "docs") (Join-Path $program "docs") -Recurse

    $zip = Join-Path $Output ("{0}-{1}-windows.zip" -f ($name -replace " ", "-"), $version)
    Write-Host "Zipping ..."
    if (Test-Path $zip) { Remove-Item $zip }
    # Python writes the zip: Compress-Archive of Windows PowerShell 5.1 puts
    # backslashes into the paths, which other unzip programs do not accept.
    uv run --group package python -m zipfile -c $zip $program
    Assert-Done "Zipping"

    $megabytes = "{0:N0} MB" -f ((Get-Item $zip).Length / 1MB)
    Write-Host ""
    Write-Host "Program: $program\$name.exe"
    Write-Host "Zip:     $zip ($megabytes)"
}
finally {
    Pop-Location
}
