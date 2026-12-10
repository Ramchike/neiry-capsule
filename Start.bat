@echo off
setlocal
cd /d "%~dp0" || exit /b 1

where py >nul 2>nul
if errorlevel 1 goto python
py -3 start.py %*
set "result=%errorlevel%"
goto done

:python
where python >nul 2>nul
if errorlevel 1 goto missing
python start.py %*
set "result=%errorlevel%"
goto done

:missing
echo Install Python 3.11 or newer from python.org.
pause
exit /b 1

:done
if not "%result%"=="0" pause
exit /b %result%
