@echo off
REM Build script for Windows audio engine using CMake

echo ========================================
echo Audio Engine Build Script
echo ========================================
echo.

REM Check if cmake is available
cmake --version >nul 2>&1
if errorlevel 1 (
    echo Error: CMake not found. Please install CMake and add it to PATH.
    echo Download from: https://cmake.org/download/
    pause
    exit /b 1
)

REM Create build directory if it doesn't exist
if not exist "build" mkdir build

REM Navigate to build directory
cd build

echo Configuring with CMake...
cmake .. -G "Visual Studio 17 2022" -A x64
if errorlevel 1 goto error

echo.
echo Building...
cmake --build . --config Release
if errorlevel 1 goto error

cd ..

echo.
echo ========================================
echo Build completed successfully!
echo ========================================
echo Executable: engine\build\Release\audio_engine.exe
echo.

pause
exit /b 0

:error
cd ..
echo.
echo Error: Build failed. See output above for details.
echo.
pause
exit /b 1

