@echo off
chcp 65001 >nul
rem Instalación desde el código fuente (alternativa al ejecutable): crea un entorno de Python y un acceso directo.
rem Installation from source (alternative to the executable): creates a Python environment and a desktop shortcut.
setlocal
cd /d "%~dp0"
echo ============================================================
echo   ABRIL-YMaze 1.0.0 - Instalacion / Installation
echo   Humberto Martinez-Orozco
echo ============================================================
echo.
set "DEST=%LOCALAPPDATA%\ABRIL-YMaze"

rem --- Python 3.10 o posterior: se prueba la version con la que se valido (3.12) y luego cualquier otra instalada
set "PY="
for %%V in (3.12 3.13 3.11 3.10 3.14 3) do (
  if not defined PY (
    py -%%V -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo No se encontro Python 3.10 o posterior.
  echo Instale Python 3.12 desde https://www.python.org/downloads/ marcando la casilla
  echo "Add python.exe to PATH" y vuelva a ejecutar este archivo.
  echo.
  echo Python 3.10 or later was not found. Install Python 3.12 from https://www.python.org/downloads/
  echo ticking "Add python.exe to PATH", then run this file again.
  pause & exit /b 1
)
echo Python:
%PY% --version

echo Copiando el programa a "%DEST%" ...
if not exist "%DEST%" mkdir "%DEST%" || ( echo No se pudo crear "%DEST%" & pause & exit /b 1 )
xcopy /e /i /y /q "abril_ymaze_app" "%DEST%\abril_ymaze_app" >nul || ( echo No se pudo copiar el programa & pause & exit /b 1 )
for %%F in (ABRIL_YMaze.pyw requirements.txt requirements-compat.txt LICENSE README.md CITATION.cff) do copy /y "%%F" "%DEST%\" >nul

rem un entorno incompleto de un intento anterior se vuelve a crear
if exist "%DEST%\.venv" if not exist "%DEST%\.venv\Scripts\python.exe" rmdir /s /q "%DEST%\.venv"
if not exist "%DEST%\.venv\Scripts\python.exe" (
  echo Creando entorno aislado de Python...
  %PY% -m venv "%DEST%\.venv" || ( echo Error creando el entorno / could not create the environment & pause & exit /b 1 )
)
echo Instalando bibliotecas (solo la primera vez; puede tardar unos minutos)...
"%DEST%\.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
"%DEST%\.venv\Scripts\python.exe" -m pip install --only-binary=:all: -r "%DEST%\requirements.txt"
if errorlevel 1 (
  echo.
  echo Las versiones exactas no estan disponibles para esta version de Python; se instalan versiones compatibles.
  echo Exact versions not available for this Python; installing compatible versions.
  "%DEST%\.venv\Scripts\python.exe" -m pip install --only-binary=:all: -r "%DEST%\requirements-compat.txt" || ( echo Error instalando bibliotecas / could not install the libraries & pause & exit /b 1 )
)

echo Creando acceso directo en el Escritorio...
powershell -NoProfile -Command "$d=$env:LOCALAPPDATA+'\ABRIL-YMaze'; $desk=[Environment]::GetFolderPath('Desktop'); Remove-Item -LiteralPath ($desk+'\ABRIL-YMaze.lnk') -ErrorAction SilentlyContinue; $s=(New-Object -ComObject WScript.Shell).CreateShortcut($desk+'\ABRIL-YMaze.lnk'); $s.TargetPath=$d+'\.venv\Scripts\pythonw.exe'; $s.Arguments='\"'+$d+'\ABRIL_YMaze.pyw\"'; $s.WorkingDirectory=$d; $s.IconLocation=$d+'\abril_ymaze_app\abril_ymaze_v1.ico,0'; $s.Description='ABRIL-YMaze 1.0.0'; $s.Save()"
rem refresca la cache de iconos de Windows para que el acceso directo muestre el icono nuevo
ie4uinit.exe -show >nul 2>nul
echo.
echo Listo. Abra ABRIL-YMaze desde el acceso directo del Escritorio.
echo Done. Open ABRIL-YMaze from the desktop shortcut.
pause
