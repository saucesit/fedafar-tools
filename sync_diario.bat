@echo off
chcp 65001 > nul
cd /d "C:\Users\FEDAFAR\fedafar-tools"
set PY="C:\Users\FEDAFAR\AppData\Local\Programs\Python\Python312\python.exe"
set REPO="C:\Users\FEDAFAR\fedafar-tools"

echo === %date% %time% === >> sync_log.txt

echo [1/5] Sincronizando stock... >> sync_log.txt
%PY% sync_stock.py >> sync_log.txt 2>&1

echo [2/5] Sincronizando lista de precios... >> sync_log.txt
%PY% sync_precios.py >> sync_log.txt 2>&1

REM El push va ACA, no al final: stock y precios ya estan listos en 4 minutos,
REM y los pasos 4 y 5 tardan horas. Si la PC se reinicia en el medio (o la
REM tarea programada se corta), los precios del dia ya llegaron a produccion.
echo [3/5] Pusheando stock y precios a Render... >> sync_log.txt
REM Sello de frescura: lo lee /api/health para avisar si los precios se congelaron.
%PY% -c "import json,datetime;json.dump({'sincronizado_en':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).isoformat(timespec='seconds')},open('sync_estado.json','w'))" >> sync_log.txt 2>&1
git -C %REPO% add stock_data.json price_list.xlsx sync_estado.json >> sync_log.txt 2>&1
git -C %REPO% diff --cached --quiet || git -C %REPO% commit -m "sync: stock y precios actualizados %date%" >> sync_log.txt 2>&1
git -C %REPO% -c http.sslBackend=openssl push >> sync_log.txt 2>&1
if errorlevel 1 (
    echo [ALERTA] El push FALLO. La app sigue con los precios anteriores. >> sync_log.txt
) else (
    echo   [OK] Push hecho. >> sync_log.txt
)

echo [4/5] Sincronizando cuentas corrientes... >> sync_log.txt
%PY% sync_cta_cte.py --todos >> sync_log.txt 2>&1

echo [5/5] Sincronizando items de facturas... >> sync_log.txt
%PY% sync_items.py --limpiar >> sync_log.txt 2>&1

echo === Fin sync %date% %time% === >> sync_log.txt
echo. >> sync_log.txt
