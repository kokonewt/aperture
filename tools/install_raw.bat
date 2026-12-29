@echo off
setlocal

rem Installs what the Develop view needs to read RAW files into the current Python:
rem   rawpy    reads ordinary RAW files and rebuilds full colour (LibRaw)
rem   ticoraw  unpacks Nikon's High Efficiency NEFs, which rawpy can't read yet
rem   onnxruntime-directml  runs subject masks and AI Denoise on the graphics card (see models.py)
rem
rem ticoraw is only published as source code, so it is compiled here. That needs Git and Rust
rem (https://rustup.rs, the default installation) and takes a few minutes.
rem
rem The TicoRAW format it decodes is patented. Look into that before sharing a build that contains it.

set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"

where cargo >nul 2>nul || (echo Rust is missing. Install it from https://rustup.rs and run this again. & goto failed)
where git >nul 2>nul || (echo Git is missing. Install it from https://git-scm.com and run this again. & goto failed)

python -m pip install numpy rawpy==0.28.0 || goto failed

rem Without its other dependencies: they are only needed for converting models.
python -m pip install --no-deps onnxruntime-directml==1.24.4 || goto failed

rem Version 0.3.0, pinned to the exact commit that was tested with Z50 II files.
python -m pip install "ticoraw @ git+https://github.com/lukaj99/ticoraw@93125f038d5487eb3d5e09b76352fadeb7ce01b3#subdirectory=crates/ticoraw-py" || goto failed

python -c "import rawpy, ticoraw, onnxruntime; print('RAW support is ready.')" || goto failed
pause
exit /b 0

:failed
echo.
echo RAW support was not installed.
pause
exit /b 1
