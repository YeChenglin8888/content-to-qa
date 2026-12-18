@echo off
pushd "%~dp0.."
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "gui.py"
) else (
    start "" python "gui.py"
)
popd