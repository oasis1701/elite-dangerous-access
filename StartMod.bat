@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHONW=%ROOT%python\pythonw.exe"
if exist "%PYTHONW%" (
    set "PYTHONPATH="
    set "PYTHONNOUSERSITE=1"
    set "PYTHONUTF8=1"
    goto run
)
set "PYTHONW=%ROOT%.venv\Scripts\pythonw.exe"
if exist "%PYTHONW%" goto run
pushd "%ROOT%"
uv sync --python 3.11
if errorlevel 1 (
    popd
    exit /b 1
)
popd
:run
start "" "%PYTHONW%" -m elite_access.windowless --project "%ROOT%." %*
exit /b 0
