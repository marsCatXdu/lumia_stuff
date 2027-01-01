@echo off
setlocal
cd /d "%~dp0"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo Install .NET Framework 4.8 for x64 Windows first.
  exit /b 1
)
if not exist BridgeWorker.exe (
  echo Run build.sh on Linux first. Copy BridgeWorker.exe to the desktop source directory.
  exit /b 1
)
if not exist ..\dist mkdir ..\dist
"%CSC%" /nologo /codepage:65001 /target:winexe /platform:x64 /langversion:5 /optimize+ /win32icon:PocketInbox.ico /out:..\dist\PocketBridgeSetup-1.0-Public.exe ^
  /resource:PocketInbox-0.3.16.appx,PocketInbox-0.3.16.appx /resource:BridgeWorker.exe,BridgeWorker.exe ^
  /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll ^
  /reference:System.IO.Compression.dll /reference:System.Xml.dll /reference:System.Xml.Linq.dll /reference:System.Security.dll ^
  Deployment.cs Engine.cs Package.cs Wizard.cs
if errorlevel 1 exit /b 1
echo Built "%~dp0..\dist\PocketBridgeSetup-1.0-Public.exe"
