# Меню установки в терминале: зависимости, их версии и то, что уже установлено.
# Запускайте через install-windows.cmd. Параметры:
#   --list        только показать список
#   --auto        поставить всё недостающее без вопросов
#   --uninstall   удалить Xray, посредника и расширение
#   --zip ФАЙЛ    взять Xray из скачанного архива
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = 'utf-8'
$Target = Join-Path $env:LOCALAPPDATA 'vless-ext'
$HostName = 'com.vless_ext.host'
$MinBrowser = 123
$PythonVersions = '3.12', '3.13', '3.14'

# ---------- Что уже установлено ----------

function Get-Pythons {
    # Возвращает таблицу "3.12" -> путь. Каждый вариант запускаем: заглушка
    # из Microsoft Store тоже называется python.
    $paths = @()
    foreach ($root in 'HKCU:\Software\Python\PythonCore', 'HKLM:\Software\Python\PythonCore') {
        foreach ($key in Get-ChildItem $root -ErrorAction SilentlyContinue) {
            $dir = (Get-ItemProperty "$($key.PSPath)\InstallPath" -ErrorAction SilentlyContinue).'(default)'
            if ($dir) { $paths += Join-Path $dir 'python.exe' }
        }
    }
    $paths += Get-Command python.exe -All -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }
    $paths += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
        ForEach-Object { $_.FullName }
    $result = @{}
    foreach ($path in $paths | Select-Object -Unique) {
        if (-not (Test-Path $path)) { continue }
        try { $v = & $path -c 'import sys; print(sys.version_info[0], sys.version_info[1])' 2>$null }
        catch { continue }
        if ($LASTEXITCODE -ne 0 -or "$v" -notmatch '^3 (\d+)$' -or [int]$Matches[1] -lt 8) { continue }
        $name = "3.$($Matches[1])"
        if (-not $result[$name]) { $result[$name] = $path }
    }
    return $result
}

function Get-XrayVersion {
    $exe = Join-Path $Target 'xray.exe'
    if (-not (Test-Path $exe)) { return }
    try { $line = & $exe version 2>$null | Select-Object -First 1 } catch { return }
    if ("$line" -match '^Xray (\S+)') { return $Matches[1] }
}

function Get-HostVersion {
    $file = Join-Path $Target 'version.txt'
    $key = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\$HostName"
    if ((Test-Path $file) -and (Test-Path $key)) { return (Get-Content $file -Raw).Trim() }
}

function Get-Browsers {
    foreach ($b in @('chrome.exe', 'Google Chrome'), @('msedge.exe', 'Microsoft Edge'), @('brave.exe', 'Brave')) {
        foreach ($root in 'HKCU:\Software', 'HKLM:\Software', 'HKLM:\Software\WOW6432Node') {
            $key = "$root\Microsoft\Windows\CurrentVersion\App Paths\$($b[0])"
            $path = (Get-ItemProperty $key -ErrorAction SilentlyContinue).'(default)'
            if (-not $path -or -not (Test-Path $path.Trim('"'))) { continue }
            $info = (Get-Item $path.Trim('"')).VersionInfo
            # Chromium тоже записывает себя как chrome.exe.
            $name = if ($info.ProductName -eq 'Chromium') { 'Chromium' } else { $b[1] }
            if ($info.ProductMajorPart -ge $MinBrowser) { "$name $($info.ProductMajorPart)"; break }
        }
    }
}

function New-Entry($id, $name, $versions, $installed, $canRepeat) {
    $installed = @($installed | Where-Object { $_ })
    $versions = @($versions)
    # Сначала предлагаем то, что уже есть, иначе первую версию из списка.
    $selected = @($versions | Where-Object { $installed -contains $_ }) + $versions | Select-Object -First 1
    [pscustomobject]@{
        Id = $id; Name = $name; Versions = $versions; Installed = $installed
        Version = $selected; Checked = $installed -notcontains $selected; CanRepeat = $canRepeat
    }
}

function Get-Entries {
    $xray = [regex]::Match((Get-Content "$PSScriptRoot\install.py" -Raw -Encoding UTF8), 'VERSION = "v([^"]+)"').Groups[1].Value
    $own = (Get-Content "$PSScriptRoot\extension\manifest.json" -Raw -Encoding UTF8 | ConvertFrom-Json).version
    $pythons = @((Get-Pythons).Keys)
    $allPythons = @($PythonVersions + $pythons | Select-Object -Unique | Sort-Object { [version]$_ })
    $browsers = @(Get-Browsers)
    $allBrowsers = $browsers
    if (-not ($browsers -like 'Google Chrome*')) { $allBrowsers = @($browsers) + 'Google Chrome' }

    New-Entry 'python' 'Python' $allPythons $pythons $false
    New-Entry 'xray' 'Xray' $xray (Get-XrayVersion) $true
    New-Entry 'host' 'Посредник и расширение' $own (Get-HostVersion) $true
    New-Entry 'browser' 'Браузер' $allBrowsers $browsers $false
}

function Test-Installed($entry) { $entry.Installed -contains $entry.Version }

# Без Python посредник и установка Xray не работают.
function Get-Problem($entries) {
    $python = $entries | Where-Object { $_.Id -eq 'python' }
    $needs = $entries | Where-Object { $_.Checked -and $_.Id -in 'xray', 'host' }
    if ($needs -and -not $python.Checked -and -not (Test-Installed $python)) {
        return 'Нужен Python: отметьте его или выберите установленную версию.'
    }
}

# ---------- Меню ----------

function Write-Entry($entry, $active) {
    $pointer = if ($active) { '>' } else { ' ' }
    $mark = if ($entry.Checked) { 'x' } else { ' ' }
    Write-Host ("{0} [{1}] {2,-34} " -f $pointer, $mark, "$($entry.Name) $($entry.Version)") -NoNewline
    if (Test-Installed $entry) { Write-Host 'Установлено' -ForegroundColor Green }
    else { Write-Host 'Не установлено' -ForegroundColor Yellow }
}

function Clear-Screen { if (-not [Console]::IsOutputRedirected) { Clear-Host } }
function Read-Key { [Console]::ReadKey($true).Key.ToString() }

function Show-Menu($entries) {
    $at = 0
    $message = ''
    while ($true) {
        $current = $entries[$at]
        Clear-Screen
        Write-Host "Установка VLESS VPN`n"
        for ($i = 0; $i -lt $entries.Count; $i++) { Write-Entry $entries[$i] ($i -eq $at) }
        Write-Host ''
        if ($current.Versions.Count -gt 1) {
            $list = $current.Versions | ForEach-Object { if ($_ -eq $current.Version) { "[$_]" } else { $_ } }
            Write-Host "Версия: $($list -join '  ')"
        }
        Write-Host 'Вверх/вниз: строка   влево/вправо: версия   пробел: галочка'
        Write-Host 'Enter: установить    Esc: выход'
        if ($message) { Write-Host "`n$message" -ForegroundColor Red }
        $message = ''

        switch (Read-Key) {
            'UpArrow' { $at = ($at + $entries.Count - 1) % $entries.Count }
            'DownArrow' { $at = ($at + 1) % $entries.Count }
            { $_ -in 'LeftArrow', 'RightArrow' } {
                $n = $current.Versions.Count
                $step = if ($_ -eq 'RightArrow') { 1 } else { $n - 1 }
                $current.Version = $current.Versions[([array]::IndexOf($current.Versions, $current.Version) + $step) % $n]
                $current.Checked = -not (Test-Installed $current)
            }
            'Spacebar' {
                if ((Test-Installed $current) -and -not $current.CanRepeat) { $message = 'Эта версия уже установлена.' }
                else { $current.Checked = -not $current.Checked }
            }
            'Enter' {
                $message = Get-Problem $entries
                if (-not $message -and -not ($entries | Where-Object { $_.Checked })) { $message = 'Ничего не выбрано.' }
                if (-not $message) { Write-Host ''; return $true }
            }
            'Escape' { return $false }
        }
    }
}

# ---------- Установка ----------

function Install-WithWinget($id, $extra) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Write-Host "Не найден winget, поэтому $id нужно установить вручную."
        return
    }
    # Условия winget, если он их покажет, принимает сам пользователь.
    winget install --exact --id $id --source winget @extra | Out-Host
}

function Install-Entries($entries, $pass) {
    $chosen = @($entries | Where-Object { $_.Checked } | ForEach-Object { $_.Id })
    $version = ($entries | Where-Object { $_.Id -eq 'python' }).Version
    $failed = @()
    if ($chosen -contains 'python') {
        Write-Host "`n== Python $version"
        Install-WithWinget "Python.Python.$version" @('--scope', 'user')
        if (-not (Get-Pythons)[$version]) { $failed += "Python $version (https://www.python.org/downloads/)" }
    }
    if ($chosen -contains 'browser') {
        Write-Host "`n== Google Chrome"
        Install-WithWinget 'Google.Chrome' @()
        if (-not (@(Get-Browsers) -like 'Google Chrome*')) { $failed += 'Google Chrome (https://www.google.com/chrome/)' }
    }
    # Посредник последним: в конце он печатает, что делать дальше.
    $python = (Get-Pythons)[$version]
    foreach ($id in 'xray', 'host') {
        if ($chosen -notcontains $id) { continue }
        $name = ($entries | Where-Object { $_.Id -eq $id }).Name
        Write-Host "`n== $name"
        if (-not $python) { $failed += "$name (нет Python)"; continue }
        & $python "$PSScriptRoot\install.py" --only $id @pass | Out-Host
        if ($LASTEXITCODE -ne 0) { $failed += $name }
    }
    if ($failed) {
        Write-Host "`nНе установлено:" -ForegroundColor Red
        $failed | ForEach-Object { Write-Host "  $_" }
        return 1
    }
    return 0
}

if ($MyInvocation.InvocationName -eq '.') { return }  # для тестов

if ($args -contains '--uninstall') {
    $python = @((Get-Pythons).Values)[0]
    if (-not $python) { Write-Host 'Для удаления нужен Python.'; exit 1 }
    & $python "$PSScriptRoot\install.py" --uninstall
    exit $LASTEXITCODE
}

Write-Host 'Проверяю, что уже установлено...'
$entries = @(Get-Entries)
if ($args -contains '--list') {
    $entries | ForEach-Object { Write-Entry $_ $false }
    exit 0
}
if ($args -contains '--auto') {
    if (-not ($entries | Where-Object { $_.Checked })) { Write-Host 'Всё уже установлено.'; exit 0 }
} else {
    if ([Console]::IsInputRedirected) { Write-Host 'Меню работает только в терминале. Без вопросов: --auto'; exit 1 }
    if (-not (Show-Menu $entries)) { Write-Host 'Отменено.'; exit 0 }
}
exit (Install-Entries $entries @($args | Where-Object { $_ -ne '--auto' }))
