@echo off
chcp 65001 >nul
rem Compila ABRIL-YMaze.exe en Windows (requiere Python 3.12 de python.org en el PATH).
rem Resultado: dist\ABRIL-YMaze\ABRIL-YMaze.exe  (y dist\ABRIL-YMaze_v1.0.0_windows.zip)
setlocal
cd /d "%~dp0\.."
set "PY="
where py >nul 2>nul && set "PY=py -3.12"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY ( echo No se encontro Python 3.12. & pause & exit /b 1 )
if not exist ".venv-build\Scripts\python.exe" ( %PY% -m venv .venv-build || ( echo Error creando el entorno & pause & exit /b 1 ) )
".venv-build\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv-build\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt pyinstaller==6.22.3 || ( echo Error instalando bibliotecas & pause & exit /b 1 )
".venv-build\Scripts\python.exe" -m PyInstaller packaging\ABRIL_YMaze.spec --noconfirm --distpath dist --workpath build || ( echo Error al compilar & pause & exit /b 1 )
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\ABRIL-YMaze' -DestinationPath 'dist\ABRIL-YMaze_v1.0.0_windows.zip'"
echo.
echo Listo: dist\ABRIL-YMaze\ABRIL-YMaze.exe
pause
