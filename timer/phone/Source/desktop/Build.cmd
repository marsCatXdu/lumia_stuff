@echo off
setlocal
cd /d "%~dp0"
set "CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo Microsoft .NET Framework C# compiler was not found.
  exit /b 1
)
"%CSC%" /nologo /target:winexe /platform:anycpu /langversion:5 /optimize+ /win32icon:PocketInbox.ico /out:..\..\Lumia1020Setup-rebuilt.exe ^
  /resource:PocketInbox-0.3.17.appx,PocketInbox-0.3.17.appx ^
  /resource:..\..\Tools\LumiaTimerCheck.appx,LumiaTimerCheck.appx ^
  /resource:..\..\Tools\LumiaTimerTrial.appx,LumiaTimerTrial.appx ^
  /reference:System.dll /reference:System.Core.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll ^
  /reference:System.IO.Compression.dll /reference:System.Xml.dll /reference:System.Xml.Linq.dll /reference:System.Security.dll ^
  Deployment.cs Kit.cs Package.cs Setup.cs
if errorlevel 1 exit /b 1
echo Built "%~dp0..\..\Lumia1020Setup-rebuilt.exe"
