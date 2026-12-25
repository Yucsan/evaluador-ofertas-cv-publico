@echo off
rem Abre la web del evaluador con doble clic (RF-117). Las rutas salen de abrir.local.txt, que no se sube.
chcp 65001 >nul
cd /d "%~dp0"
set "PERFIL="
set "SALIDA="
set "CONFIG="
set "PUERTO="

if not exist "abrir.local.txt" goto sin_fichero
for /f "usebackq eol=# tokens=1,* delims==" %%a in ("abrir.local.txt") do set "%%a=%%~b"

if not defined PERFIL goto sin_perfil
if not defined SALIDA goto sin_salida
if not exist "%PERFIL%" goto perfil_no_existe
if defined CONFIG if not exist "%CONFIG%" goto config_no_existe
if not exist ".venv\Scripts\python.exe" goto sin_venv
if not defined PUERTO set "PUERTO=8000"
rem Si el puerto ya está ocupado, el navegador abriría la otra web.
powershell -NoProfile -Command "try{$l=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,%PUERTO%);$l.Start();$l.Stop()}catch{exit 1}"
if errorlevel 1 goto puerto_ocupado
rem Una barra final escaparía la comilla que cierra la ruta.
if "%SALIDA:~-1%"=="\" set "SALIDA=%SALIDA%."

echo Arrancando la web en http://127.0.0.1:%PUERTO% ... Cierra esta ventana para pararla.
rem En otro proceso: espera a que la web responda y entonces abre el navegador.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command ^
  "for($i=0;$i -lt 120;$i++){try{$null=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2" ^
  "'http://127.0.0.1:%PUERTO%/api/sesion';Start-Process 'http://127.0.0.1:%PUERTO%/';break}" ^
  "catch{Start-Sleep -Milliseconds 500}}"

if defined CONFIG goto con_config
".venv\Scripts\python.exe" -m evaluador web --perfil "%PERFIL%" --salida "%SALIDA%" --puerto %PUERTO% --sin-navegador
goto fin

:con_config
".venv\Scripts\python.exe" -m evaluador web --perfil "%PERFIL%" --salida "%SALIDA%" ^
  --config "%CONFIG%" --puerto %PUERTO% --sin-navegador

:fin
if not errorlevel 1 exit /b 0
goto error

:sin_fichero
echo Falta el fichero abrir.local.txt en esta carpeta.
echo Créalo con estas líneas, con tus rutas completas:
echo   PERFIL=C:\ruta\a\perfil.yaml
echo   SALIDA=C:\ruta\a\la\carpeta\de\salida
echo   CONFIG=C:\ruta\a\config.toml   - opcional
echo   PUERTO=8000                    - opcional
goto error

:sin_perfil
echo Falta PERFIL= en abrir.local.txt: la ruta de tu perfil.yaml.
goto error

:sin_salida
echo Falta SALIDA= en abrir.local.txt: la carpeta donde guardar los resultados.
goto error

:perfil_no_existe
echo No existe el perfil "%PERFIL%". Revisa PERFIL= en abrir.local.txt.
goto error

:config_no_existe
echo No existe la configuración "%CONFIG%". Revisa CONFIG= en abrir.local.txt.
goto error

:puerto_ocupado
echo El puerto %PUERTO% ya está en uso: seguramente tienes otra web del evaluador abierta.
echo Ciérrala y vuelve a abrir, o pon otro PUERTO= en abrir.local.txt.
goto error

:sin_venv
echo Falta el entorno .venv. Créalo una vez, desde esta carpeta:
echo   python -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -e .

:error
echo.
pause
exit /b 1
