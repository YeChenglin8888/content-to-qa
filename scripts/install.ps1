$ErrorActionPreference = 'Stop'

$RepoUrl = 'https://github.com/YeChenglin8888/content-to-qa.git'
$ZipUrl = 'https://github.com/YeChenglin8888/content-to-qa/archive/refs/heads/main.zip'
$InstallDir = if ($env:CONTENT_TO_QA_DIR) { $env:CONTENT_TO_QA_DIR } else { Join-Path $env:LOCALAPPDATA 'content-to-qa' }

Write-Host '=== content-to-qa Windows Installer ===' -ForegroundColor Cyan

# 1. Check Python 3.10+
$pyCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyCmd) {
    Write-Host 'ERROR: Python 3.10+ is required. Download from https://www.python.org/downloads/' -ForegroundColor Red
    exit 1
}
$pyVerOk = & $pyCmd.Source -c "import sys; print('OK' if sys.version_info >= (3, 10) else 'OLD')"
if ($pyVerOk -ne 'OK') {
    Write-Host 'ERROR: Python 3.10+ is required. Please upgrade Python: https://www.python.org/downloads/' -ForegroundColor Red
    exit 1
}

# 2. Download or update repository
$gitCmd = Get-Command git -ErrorAction SilentlyContinue
if ($gitCmd) {
    if (Test-Path (Join-Path $InstallDir '.git')) {
        Write-Host "Updating existing repository in $InstallDir ..."
        & $gitCmd.Source -C $InstallDir pull --ff-only
    } else {
        $parent = Split-Path -Parent $InstallDir
        if ($parent) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
        Write-Host "Cloning repository into $InstallDir ..."
        & $gitCmd.Source clone --depth 1 $RepoUrl $InstallDir
    }
} else {
    Write-Host 'Git not found, downloading ZIP archive ...'
    $tmpZip = Join-Path $env:TEMP ("content-to-qa-" + [Guid]::NewGuid().ToString('N') + '.zip')
    $tmpExtract = Join-Path $env:TEMP ("content-to-qa-" + [Guid]::NewGuid().ToString('N'))
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
        Expand-Archive -Path $tmpZip -DestinationPath $tmpExtract -Force
        $extractedRoot = Get-ChildItem -Path $tmpExtract -Directory | Select-Object -First 1
        if (-not $extractedRoot) { throw 'Failed to locate extracted repository folder.' }

        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
        Get-ChildItem -Path $extractedRoot.FullName -Force | ForEach-Object {
            if ($_.Name -eq 'config.json' -and (Test-Path (Join-Path $InstallDir 'config.json'))) {
                return
            }
            Copy-Item -Path $_.FullName -Destination $InstallDir -Recurse -Force
        }
    } finally {
        if (Test-Path $tmpZip) { Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue }
        if (Test-Path $tmpExtract) { Remove-Item $tmpExtract -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

# 3. Create Desktop Shortcut
$deskDir = [Environment]::GetFolderPath('Desktop')
$shortcutName = 'JSONL' + [char]0x8F6C + [char]0x95EE + [char]0x7B54 + [char]0x5BF9 + '.lnk'
$shortcutPath = Join-Path $deskDir $shortcutName

$pywCmd = Get-Command pythonw -ErrorAction SilentlyContinue
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($shortcutPath)
if ($pywCmd) {
    $sc.TargetPath = $pywCmd.Source
    $sc.Arguments = '"' + (Join-Path $InstallDir 'gui.py') + '"'
} else {
    $sc.TargetPath = Join-Path $InstallDir 'scripts\start-gui.bat'
}
$sc.WorkingDirectory = $InstallDir
$sc.IconLocation = "$env:SystemRoot\System32\imageres.dll,109"
$sc.Description = 'JSONL to QA Pairs Converter'
$sc.Save()

Write-Host ''
Write-Host 'Installation complete!' -ForegroundColor Green
Write-Host "Install Dir : $InstallDir"
Write-Host "Shortcut    : $shortcutPath"
Write-Host 'Double-click the desktop shortcut to launch the GUI.'