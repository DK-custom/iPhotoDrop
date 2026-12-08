# iPhone Import — быстрое копирование фото и видео с iPhone в папку на ПК.
# Читает только список файлов (без превью и индексации), показывает таблицу,
# копирует отмеченное в папки ГГГГ-ММ и запоминает скопированное (.iphone-import.txt).
param(
    [string]$Dcim,      # для теста: обычная папка вместо iPhone
    [string]$Dest,
    [int]$Days = 0,     # 0 = всё
    [switch]$NoGui
)

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$ErrorActionPreference = 'Stop'

$MediaExt = '.jpg','.jpeg','.heic','.heif','.png','.gif','.webp','.dng','.mov','.mp4','.m4v','.avi','.3gp','.hevc'
$SettingsDir  = Join-Path $env:APPDATA 'iPhoneImport'
$SettingsFile = Join-Path $SettingsDir 'dest.txt'
$shell = New-Object -ComObject Shell.Application
$script:cancel = $false
$script:ui = $null

function Status([string]$msg, [int]$done = -1, [int]$total = 0) {
    if ($script:ui) {
        $script:ui.Status.Text = $msg
        if ($total -gt 0) { $script:ui.Bar.Maximum = $total; $script:ui.Bar.Value = [Math]::Max(0, [Math]::Min($done, $total)) }
        [System.Windows.Forms.Application]::DoEvents()
    } else { Write-Host $msg }
}

function Get-PhoneRoot {
    if ($Dcim) { return $shell.NameSpace($Dcim) }
    foreach ($dev in $shell.NameSpace(17).Items()) {          # 17 = «Этот компьютер»
        if ($dev.Name -notmatch 'iPhone|iPad|Apple') { continue }
        try {
            foreach ($storage in $dev.GetFolder.Items()) {
                if (-not $storage.IsFolder) { continue }
                $root = $storage.GetFolder
                $items = @($root.Items())
                foreach ($d in $items) { if ($d.Name -eq 'DCIM') { return $d.GetFolder } }
                if ($items.Count -gt 0) { return $root }   # новые iOS: папки ГГГГММ_x прямо в Internal Storage
            }
        } catch { }
        throw "iPhone найден, но фото недоступны. Разблокируйте телефон и нажмите «Доверять» на экране iPhone, затем повторите."
    }
    throw "iPhone не найден. Подключите кабелем и разблокируйте. Нужен драйвер Apple (приложение «Apple Devices» или iTunes)."
}

function Read-Manifest([string]$dest) {
    $seen = New-Object 'System.Collections.Generic.HashSet[string]'
    $m = Join-Path $dest '.iphone-import.txt'
    if (Test-Path -LiteralPath $m) { foreach ($l in [IO.File]::ReadAllLines($m)) { [void]$seen.Add($l) } }
    return ,$seen
}

# Список фото/видео на телефоне. При периоде читаются только папки нужных месяцев.
function Get-PhoneFiles([string]$dest, [int]$days) {
    $script:cancel = $false
    $root = Get-PhoneRoot
    $seen = Read-Manifest $dest
    $since = if ($days -gt 0) { (Get-Date).Date.AddDays(-$days) } else { [datetime]::MinValue }
    $subs = @($root.Items() | Where-Object { $_.IsFolder })
    $rows = New-Object System.Collections.ArrayList
    $i = 0
    foreach ($sub in $subs) {
        $i++
        if ($script:cancel) { break }
        if ($days -gt 0 -and $sub.Name -match '^(\d{4})(\d{2})_') {
            $monthEnd = (Get-Date -Year ([int]$matches[1]) -Month ([int]$matches[2]) -Day 1).Date.AddMonths(1)
            if ($monthEnd -le $since) { continue }
        }
        Status "Читаю папку $($sub.Name) ($i из $($subs.Count)), найдено файлов: $($rows.Count)" $i $subs.Count
        foreach ($it in $sub.GetFolder.Items()) {
            if ($it.IsFolder) { continue }
            $name = [string]$it.Name
            if (-not [IO.Path]::GetExtension($name)) {      # Проводник скрывает расширения
                try { $n = $it.ExtendedProperty('System.FileName'); if ($n) { $name = [string]$n } } catch { }
            }
            if ($MediaExt -notcontains [IO.Path]::GetExtension($name).ToLower()) { continue }
            # iPhone отдаёт Size=0 и пустую ModifyDate — берём расширенные свойства
            $size = [long]$it.Size
            if ($size -le 0) { try { $size = [long]$it.ExtendedProperty('System.Size') } catch { } }
            $date = [datetime]$it.ModifyDate
            if ($date.Year -lt 2000) {
                try { $d = $it.ExtendedProperty('System.DateCreated'); if ($d) { $date = [datetime]$d } } catch { }
            }
            if ($date -lt $since) { continue }
            $key = "$($sub.Name)/$name|$size"
            [void]$rows.Add([pscustomobject]@{ Item = $it; Folder = $sub.Name; Name = $name; Date = $date
                Size = $size; Key = $key; Done = $seen.Contains($key) })
        }
    }
    return @($rows | Sort-Object Date -Descending)
}

# Ждём, пока в пустой папке .incoming появится файл и Проводник закончит его писать.
function Wait-Staged([string]$stage, [double]$timeoutSec, [long]$expected = 0) {
    $sw = [Diagnostics.Stopwatch]::StartNew(); $last = -1
    while ($sw.Elapsed.TotalSeconds -lt $timeoutSec) {
        if ($script:ui) { [System.Windows.Forms.Application]::DoEvents() }
        Start-Sleep -Milliseconds 50
        $f = Get-ChildItem -LiteralPath $stage -File | Select-Object -First 1
        if (-not $f) { continue }
        try { $s = [IO.File]::Open($f.FullName, 'Open', 'Read', 'None'); $len = $s.Length; $s.Close() } catch { continue }
        if ($len -gt 0 -and ($len -eq $expected -or $len -eq $last)) { return $f }
        $last = $len
    }
    return $null
}

# Копирует строки по одному через временную папку (без диалогов замены). $onDone вызывается после каждого файла.
function Copy-PhoneFiles($rows, [string]$dest, [scriptblock]$onDone) {
    $script:cancel = $false
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    $manifest = Join-Path $dest '.iphone-import.txt'
    $stage = Join-Path $dest '.incoming'
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Get-ChildItem -LiteralPath $stage -File | Remove-Item -Force
    $stageNs = $shell.NameSpace($stage)
    $copied = 0; $bytes = 0L; $sw = [Diagnostics.Stopwatch]::StartNew(); $total = @($rows).Count; $err = $null

    foreach ($t in ($rows | Sort-Object Date)) {
        if ($script:cancel) { $err = 'Остановлено.'; break }
        Status ("{0} ({1:N1} МБ)  —  {2} из {3}" -f $t.Name, ($t.Size / 1MB), $copied, $total) $copied $total
        $stageNs.CopyHere($t.Item, 4 + 16 + 512 + 1024)       # без окна прогресса и вопросов
        $f = Wait-Staged $stage (90 + $t.Size / 2MB) $t.Size
        if (-not $f) { $err = "Не удалось скопировать $($t.Name). Проверьте, что iPhone разблокирован, и запустите снова — уже скопированное не повторится."; break }
        $month = if ($t.Date.Year -ge 2000) { $t.Date.ToString('yyyy-MM') } else { 'без даты' }
        $dir = Join-Path $dest $month
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
        $target = Join-Path $dir $f.Name
        if ((Test-Path -LiteralPath $target) -and (Get-Item -LiteralPath $target).Length -eq $f.Length) {
            Remove-Item -LiteralPath $f.FullName -Force          # уже есть такой же
        } else {
            $n = 1
            while (Test-Path -LiteralPath $target) {
                $target = Join-Path $dir ("{0}_{1}{2}" -f [IO.Path]::GetFileNameWithoutExtension($f.Name), $n++, $f.Extension)
            }
            Move-Item -LiteralPath $f.FullName -Destination $target
        }
        [IO.File]::AppendAllText($manifest, $t.Key + "`r`n", [Text.Encoding]::UTF8)
        $t.Done = $true
        $copied++; $bytes += $f.Length
        if ($onDone) { & $onDone $t }
    }
    Remove-Item -LiteralPath $stage -Force -ErrorAction SilentlyContinue
    $speed = if ($sw.Elapsed.TotalSeconds -gt 0) { [Math]::Round($bytes / 1MB / $sw.Elapsed.TotalSeconds, 1) } else { 0 }
    Status ("Скопировано {0} из {1}, {2:N0} МБ, {3} МБ/с. {4}" -f $copied, $total, ($bytes / 1MB), $speed, $err) $copied $total
    if ($err -and $err -ne 'Остановлено.') { throw $err }
}

if ($NoGui) {
    $rows = Get-PhoneFiles $Dest $Days
    $new = @($rows | Where-Object { -not $_.Done })
    Write-Host "Найдено $($rows.Count), новых $($new.Count)."
    if ($new.Count) { Copy-PhoneFiles $new $Dest $null }
    return
}

# ---------- Окно ----------
[System.Windows.Forms.Application]::EnableVisualStyles()
$defaultDest = Join-Path ([Environment]::GetFolderPath('MyPictures')) 'iPhone'
if (Test-Path $SettingsFile) { $saved = (Get-Content -LiteralPath $SettingsFile -Raw -Encoding UTF8).Trim(); if ($saved) { $defaultDest = $saved } }

$form = New-Object Windows.Forms.Form -Property @{
    Text = 'iPhone → ПК: фото и видео'; Size = '900,640'; StartPosition = 'CenterScreen'
    Font = New-Object Drawing.Font('Segoe UI', 10); MinimumSize = '700,450'
}
$lbl = New-Object Windows.Forms.Label -Property @{ Text = 'Куда копировать:'; Location = '12,14'; AutoSize = $true }
$txt = New-Object Windows.Forms.TextBox -Property @{ Text = $defaultDest; Location = '140,11'; Width = 610; Anchor = 'Top,Left,Right' }
$btnBrowse = New-Object Windows.Forms.Button -Property @{ Text = 'Обзор...'; Location = '758,9'; Width = 112; Anchor = 'Top,Right' }

$cmb = New-Object Windows.Forms.ComboBox -Property @{ Location = '12,50'; Width = 150; DropDownStyle = 'DropDownList' }
$periods = [ordered]@{ 'За 7 дней' = 7; 'За 30 дней' = 30; 'За 90 дней' = 90; 'За год' = 365; 'Всё' = 0 }
$periods.Keys | ForEach-Object { [void]$cmb.Items.Add($_) }; $cmb.SelectedIndex = 1
$btnScan = New-Object Windows.Forms.Button -Property @{ Text = 'Показать файлы'; Location = '170,47'; Width = 140; Height = 30 }
$btnAll  = New-Object Windows.Forms.Button -Property @{ Text = 'Все новые'; Location = '318,47'; Width = 100; Height = 30 }
$btnNone = New-Object Windows.Forms.Button -Property @{ Text = 'Снять'; Location = '424,47'; Width = 70; Height = 30 }
$btnGo   = New-Object Windows.Forms.Button -Property @{ Text = 'Скопировать отмеченные'; Location = '502,47'; Width = 190; Height = 30; Enabled = $false }
$btnStop = New-Object Windows.Forms.Button -Property @{ Text = 'Стоп'; Location = '698,47'; Width = 60; Height = 30; Enabled = $false }
$btnOpen = New-Object Windows.Forms.Button -Property @{ Text = 'Открыть папку'; Location = '764,47'; Width = 106; Height = 30; Anchor = 'Top,Right' }

$list = New-Object Windows.Forms.ListView -Property @{
    Location = '12,86'; Size = '858,456'; View = 'Details'; CheckBoxes = $true; FullRowSelect = $true
    GridLines = $true; Anchor = 'Top,Bottom,Left,Right'; HideSelection = $false
}
foreach ($c in @(@('Файл', 230), @('Дата', 150), @('Размер', 100), @('Папка на iPhone', 140), @('Статус', 200))) {
    [void]$list.Columns.Add($c[0], $c[1])
}
$list.Columns[2].TextAlign = 'Right'
$bar = New-Object Windows.Forms.ProgressBar -Property @{ Location = '12,550'; Width = 858; Height = 14; Anchor = 'Bottom,Left,Right' }
$status = New-Object Windows.Forms.Label -Property @{ Location = '12,568'; Width = 858; Height = 22; Anchor = 'Bottom,Left,Right'; AutoEllipsis = $true
    Text = 'Подключите и разблокируйте iPhone, выберите период и нажмите «Показать файлы».' }
$form.Controls.AddRange(@($lbl, $txt, $btnBrowse, $cmb, $btnScan, $btnAll, $btnNone, $btnGo, $btnStop, $btnOpen, $list, $bar, $status))
$script:ui = @{ Status = $status; Bar = $bar }
$script:filling = $false

function Update-Summary {
    $n = 0; $sz = 0L
    foreach ($li in $list.CheckedItems) { $n++; $sz += $li.Tag.Size }
    $all = $list.Items.Count; $new = @($list.Items | Where-Object { -not $_.Tag.Done }).Count
    $status.Text = "Файлов: $all, новых: $new. Отмечено: $n ({0:N0} МБ)." -f ($sz / 1MB)
    $btnGo.Enabled = $n -gt 0
}
function Set-RowDone($li) {
    $li.SubItems[4].Text = 'уже скопирован'; $li.ForeColor = [Drawing.Color]::Gray; $li.Checked = $false
}
function Set-Busy([bool]$busy) {
    foreach ($b in $btnScan, $btnAll, $btnNone, $cmb, $txt, $btnBrowse) { $b.Enabled = -not $busy }
    $btnStop.Enabled = $busy
    if ($busy) { $btnGo.Enabled = $false }
}

$list.Add_ItemChecked({ if (-not $script:filling) { Update-Summary } })
# сортировка по клику на заголовок
$list.Add_ColumnClick({
    param($s, $e)
    $col = $e.Column
    $script:sortDesc = if ($script:sortCol -eq $col) { -not $script:sortDesc } else { $col -eq 1 -or $col -eq 2 }
    $script:sortCol = $col
    $prop = @('Name', 'Date', 'Size', 'Folder', 'Done')[$col]
    $items = @($list.Items | ForEach-Object { $_ }) | Sort-Object { $_.Tag.$prop } -Descending:$script:sortDesc
    $script:filling = $true; $list.BeginUpdate(); $list.Items.Clear(); $list.Items.AddRange([Windows.Forms.ListViewItem[]]$items); $list.EndUpdate(); $script:filling = $false
})

$btnBrowse.Add_Click({
    $d = New-Object Windows.Forms.FolderBrowserDialog -Property @{ SelectedPath = $txt.Text; Description = 'Папка для фото с iPhone' }
    if ($d.ShowDialog() -eq 'OK') { $txt.Text = $d.SelectedPath }
})
$btnOpen.Add_Click({ if (Test-Path -LiteralPath $txt.Text) { Start-Process explorer.exe $txt.Text } })
$btnStop.Add_Click({ $script:cancel = $true; $status.Text = 'Останавливаю...' })
$btnAll.Add_Click({ $script:filling = $true; foreach ($li in $list.Items) { $li.Checked = -not $li.Tag.Done }; $script:filling = $false; Update-Summary })
$btnNone.Add_Click({ $script:filling = $true; foreach ($li in $list.Items) { $li.Checked = $false }; $script:filling = $false; Update-Summary })

$btnScan.Add_Click({
    Set-Busy $true; $list.Items.Clear(); $bar.Value = 0
    try {
        $rows = Get-PhoneFiles $txt.Text $periods[$cmb.SelectedItem]
        $script:filling = $true; $list.BeginUpdate()
        $items = foreach ($r in $rows) {
            $li = New-Object Windows.Forms.ListViewItem($r.Name)
            [void]$li.SubItems.Add($r.Date.ToString('dd.MM.yyyy HH:mm'))
            [void]$li.SubItems.Add(('{0:N1} МБ' -f ($r.Size / 1MB)))
            [void]$li.SubItems.Add($r.Folder)
            [void]$li.SubItems.Add('новый')
            $li.Tag = $r
            if ($r.Done) { Set-RowDone $li } else { $li.Checked = $true }
            $li
        }
        if ($items) { $list.Items.AddRange([Windows.Forms.ListViewItem[]]@($items)) }
        $list.EndUpdate(); $script:filling = $false
        $script:sortCol = 1; $script:sortDesc = $true
        Set-Busy $false; Update-Summary
        if ($script:cancel) { $status.Text = "Остановлено. " + $status.Text }
    } catch {
        $list.EndUpdate(); $script:filling = $false; Set-Busy $false
        $status.Text = 'Ошибка'
        [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, 'iPhone', 'OK', 'Warning')
    }
})

$btnGo.Add_Click({
    $checked = @($list.CheckedItems | ForEach-Object { $_ })
    if (-not $checked) { return }
    Set-Busy $true; $bar.Value = 0
    $byRow = @{}; foreach ($li in $checked) { $byRow[$li.Tag.Key] = $li }
    try {
        New-Item -ItemType Directory -Force -Path $SettingsDir | Out-Null
        Set-Content -LiteralPath $SettingsFile -Value $txt.Text -Encoding UTF8
        Copy-PhoneFiles @($checked | ForEach-Object { $_.Tag }) $txt.Text {
            param($row)
            $li = $byRow[$row.Key]; $script:filling = $true; Set-RowDone $li; $li.SubItems[4].Text = 'скопирован'; $li.EnsureVisible(); $script:filling = $false
        }
    } catch {
        [void][Windows.Forms.MessageBox]::Show($_.Exception.Message, 'iPhone', 'OK', 'Warning')
    } finally {
        $msg = $status.Text; Set-Busy $false; Update-Summary; $status.Text = $msg
    }
})
$form.Add_FormClosing({ $script:cancel = $true })
[void]$form.ShowDialog()
