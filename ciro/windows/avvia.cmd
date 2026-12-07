@echo off
rem Windows: starts Ciro's local server and opens the page (#91). Same as avvia.command on macOS.
rem   ciro\windows\avvia.cmd            server + browser
rem   ciro\windows\avvia.cmd --server   server only (Task Scheduler at login)
cd /d "%~dp0.."
if "%FACCIA_PORTA%"=="" set FACCIA_PORTA=8765
rem personal settings: %APPDATA%\ciro\env.cmd (set CIRO_UTENTE=..., set CIRO_PYTHON=...)
if exist "%APPDATA%\ciro\env.cmd" call "%APPDATA%\ciro\env.cmd"
if "%CIRO_PYTHON%"=="" set CIRO_PYTHON=%USERPROFILE%\.local\share\kokoro\venv\Scripts\python.exe
if not "%1"=="--server" start "" cmd /c "timeout /t 5 >nul & start http://127.0.0.1:%FACCIA_PORTA%/"
"%CIRO_PYTHON%" -I server.py %FACCIA_PORTA%
