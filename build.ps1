# Сборка: тест логики → exe (PyInstaller) → самопроверка с iPhone (если подключён) → установщик (Inno Setup)
# Внешние программы пишут прогресс в stderr — в PS 5.1 это не ошибка; успех проверяем по коду возврата.
Set-Location $PSScriptRoot
$r = $PSScriptRoot
function Check($what) { if ($LASTEXITCODE -ne 0) { Write-Host "ОШИБКА: $what (код $LASTEXITCODE)"; exit 1 } }

& .\.venv\Scripts\python.exe tests\test_library.py; Check 'тест логики'
& .\.venv\Scripts\python.exe tests\test_rotate.py; Check 'тест поворота'
Remove-Item build -Recurse -Force -ErrorAction SilentlyContinue
cmd /c ".venv\Scripts\pyinstaller.exe --noconfirm --windowed --name iPhotoDrop --icon `"$r\assets\icon.ico`" --add-data `"$r\assets\icon.ico;assets`" --paths `"$r\app`" --hidden-import win32com.client --hidden-import pythoncom --exclude-module tkinter --distpath build\dist --workpath build\work --specpath build app\main.py > build.log 2>&1"
Check 'PyInstaller (см. build.log)'
$f = "$env:TEMP\ipd-selftest.txt"; Remove-Item $f -ErrorAction SilentlyContinue
Start-Process build\dist\iPhotoDrop\iPhotoDrop.exe -ArgumentList '--selftest', $f -Wait
Write-Host "selftest: $(Get-Content $f)"
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" /Q installer\iPhotoDrop.iss; Check 'Inno Setup'
Get-ChildItem dist-installer | ForEach-Object { Write-Host "$($_.FullName)  $([math]::Round($_.Length / 1MB, 1)) MB  $($_.LastWriteTime)" }
