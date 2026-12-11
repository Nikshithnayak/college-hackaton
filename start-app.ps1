Write-Host "Starting Casefile / VeriLens Backend (port 8000) and Frontend (port 3000)..." -ForegroundColor Cyan

$backendCmd = "cd d:\ceaton\backend; d:\ceaton\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000"
$frontendCmd = "cd d:\ceaton\frontend; npm run start"

Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontendCmd

Write-Host "Launched both windows! Open http://localhost:3000 once ready." -ForegroundColor Green
