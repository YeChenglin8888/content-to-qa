@echo off
setlocal
pushd "%~dp0.."
set "REPO_DIR=%CD%"
popd

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$repo = '%REPO_DIR%';" ^
  "$pyw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source;" ^
  "$desk = [Environment]::GetFolderPath('Desktop');" ^
  "$lnkName = 'JSONL' + [char]0x8F6C + [char]0x95EE + [char]0x7B54 + [char]0x5BF9 + '.lnk';" ^
  "$lnkPath = Join-Path $desk $lnkName;" ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "$sc = $ws.CreateShortcut($lnkPath);" ^
  "if ($pyw) { $sc.TargetPath = $pyw; $sc.Arguments = '\"' + (Join-Path $repo 'gui.py') + '\"'; } else { $sc.TargetPath = Join-Path $repo 'scripts\start-gui.bat'; }" ^
  "$sc.WorkingDirectory = $repo;" ^
  "$sc.IconLocation = $env:SystemRoot + '\System32\imageres.dll,109';" ^
  "$sc.Description = 'JSONL to QA Pairs Converter';" ^
  "$sc.Save();" ^
  "Write-Host ('Shortcut created: ' + $lnkPath) -ForegroundColor Green"

echo.
pause