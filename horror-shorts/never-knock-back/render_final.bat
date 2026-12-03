@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Never Knock Back - final render
echo.
echo  ==========================================================
echo   NEVER KNOCK BACK - final render on this PC
echo   1080x1920, 30 fps, Eevee, 32 samples, ray tracing
echo  ==========================================================
echo.

rem ---------- 1. Blender 4.2.9 portable --------------------------------------
set "BLDIR=%~dp0_tmp\blender-4.2.9-windows-x64"
if exist "%BLDIR%\blender.exe" (
  echo [1/4] Blender 4.2.9 is already here.
) else (
  echo [1/4] Downloading Blender 4.2.9 portable - about 350 MB, a few minutes...
  if not exist "_tmp" mkdir "_tmp"
  curl -L --progress-bar -o "_tmp\blender.zip" "https://download.blender.org/release/Blender4.2/blender-4.2.9-windows-x64.zip"
  if errorlevel 1 goto fail
  echo       Unpacking - about a minute...
  tar -xf "_tmp\blender.zip" -C "_tmp"
  if errorlevel 1 goto fail
  del "_tmp\blender.zip"
)

rem ---------- the finished soundtrack -----------------------------------------
if not exist "_tmp\mix.wav" if exist "never-knock-back_mix.wav" copy /y "never-knock-back_mix.wav" "_tmp\mix.wav" >nul
if not exist "_tmp\mix.wav" (
  echo.
  echo  The soundtrack is missing. Put never-knock-back_mix.wav next to this .bat file and run it again.
  goto fail
)

rem ---------- 2. render the frames --------------------------------------------
echo.
echo [2/4] Rendering 1170 frames into _tmp\frames.
echo       Expect about 1-2 s a frame on the GPU, so roughly 20-40 minutes.
echo       Frames already on disk are skipped: you can close this window and run it again to carry on.
echo       Each finished frame prints a line starting with FRAME.
echo.
"%BLDIR%\blender.exe" -b --factory-startup -P scene.py -- render --pct 100 --samples 32 --rtscale 1
if errorlevel 1 goto fail

rem ---------- 3. python helpers -----------------------------------------------
echo.
echo [3/4] Checking Python helpers - Pillow, numpy, imageio-ffmpeg...
set "PY=python"
where python >nul 2>nul || set "PY=py"
%PY% -m pip install --quiet --disable-pip-version-check pillow numpy imageio-ffmpeg
if errorlevel 1 goto fail

rem ---------- 4. captions + encode + checks -----------------------------------
echo.
echo [4/4] Burning in captions and encoding the MP4 - about 2-4 minutes...
%PY% edit.py frames
if errorlevel 1 goto fail
echo.
echo Checking loudness and motion...
%PY% qc.py --no-whisper
echo.
echo  ==========================================================
echo   DONE:  "%~dp0final video\never-knock-back.mp4"
echo  ==========================================================
start "" "%~dp0final video"
pause
exit /b 0

:fail
echo.
echo  Something went wrong - scroll up for the error. Run this file again to resume.
pause
exit /b 1
