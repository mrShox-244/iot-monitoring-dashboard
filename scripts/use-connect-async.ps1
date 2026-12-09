# Replace the blocking mqttc.connect(...) with connect_async(...) in app.py,
# so the web server starts even when the MQTT broker is unreachable.

$path = Join-Path $PWD "app.py"
$code = Get-Content -Raw $path
$code = $code -replace 'mqttc\.connect\(([^)]+)\)', 'mqttc.connect_async($1)'
[System.IO.File]::WriteAllText($path, ($code -replace "`r`n", "`n"), (New-Object System.Text.UTF8Encoding $false))

git add app.py
git commit -m "Use non-blocking connect_async for MQTT client startup"
git push origin main
