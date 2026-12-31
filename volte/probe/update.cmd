@echo off
setlocal
set "sdk=%ProgramFiles(x86)%\Microsoft SDKs\Windows Phone\v8.1\Tools\AppDeploy\AppDeployCmd.exe"
if not exist "%sdk%" set "sdk=%ProgramFiles%\Microsoft SDKs\Windows Phone\v8.1\Tools\AppDeploy\AppDeployCmd.exe"
if not exist "%sdk%" (
    echo Windows Phone 8.1 AppDeployCmd.exe was not found. Use Update in your deployment tool.
    pause
    exit /b 1
)
if not exist "%~dp0LumiaQmiProbe.appx" (
    echo Extract the ZIP and keep the APPX next to update.cmd.
    pause
    exit /b 1
)
echo Updating the installed Lumia QMI Probe over USB. Keep the phone awake.
"%sdk%" /update "%~dp0LumiaQmiProbe.appx" /targetdevice:de
set "result=%errorlevel%"
echo If deployment failed, keep the old app installed and record the error above.
pause
exit /b %result%
