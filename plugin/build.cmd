@echo off
rem Builds RLPracticeHubHost.dll (BakkesMod plugin). Needs Visual Studio 2022 (C++ workload) and the
rem BakkesMod SDK cloned to build\BakkesModSDK:  git clone --depth 1 https://github.com/bakkesmodorg/BakkesModSDK build\BakkesModSDK
setlocal
set ROOT=%~dp0..
set SDK=%ROOT%\build\BakkesModSDK
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -property installationPath`) do set "VS=%%i"
call "%VS%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not exist "%ROOT%\build\plugin" mkdir "%ROOT%\build\plugin"
rem ImGui 1.75 (plugin\imgui, from the BakkesMod plugin template) matches the version BakkesMod draws with
cl /nologo /std:c++20 /EHsc /O2 /MD /LD /DNDEBUG /DWIN32_LEAN_AND_MEAN /DNOMINMAX /utf-8 /I "%SDK%\include" /I "%~dp0." /I "%~dp0imgui" ^
   "%~dp0RLPracticeHubHost.cpp" "%~dp0imgui\imgui.cpp" "%~dp0imgui\imgui_draw.cpp" "%~dp0imgui\imgui_widgets.cpp" ^
   /Fo"%ROOT%\build\plugin\\" /Fe"%~dp0RLPracticeHubHost.dll" ^
   /link "%SDK%\lib\pluginsdk.lib" winhttp.lib user32.lib ole32.lib windowscodecs.lib crypt32.lib xinput.lib ^
   /IMPLIB:"%ROOT%\build\plugin\RLPracticeHubHost.lib" || exit /b 1
echo built %~dp0RLPracticeHubHost.dll
