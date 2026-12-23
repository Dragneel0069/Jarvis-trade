param([switch]$NoAutostart,[switch]$NoStart)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) {throw 'Install 64-bit Python 3.12 including py launcher.'}
}
& '.\.venv\Scripts\python.exe' -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) {throw 'Dependencies failed.'}
if (!(Test-Path -LiteralPath '.env')) {Copy-Item -LiteralPath '.env.example' -Destination '.env'}
& '.\.venv\Scripts\python.exe' -c "from safety import Settings; c=Settings();print(c.mode,c.reason())"
if ($LASTEXITCODE -ne 0) {throw 'Check .env settings.'}
if (!$NoAutostart) {
    $target=Join-Path ([Environment]::GetFolderPath('Startup')) 'Trading_jarvis.lnk'
    $link=(New-Object -ComObject WScript.Shell).CreateShortcut($target)
    $link.TargetPath=Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
    $link.Arguments='"'+(Join-Path $PSScriptRoot 'supervise.py')+'"'
    $link.WorkingDirectory=$PSScriptRoot
    $link.Save()
}
if (!$NoStart) {Start-Process -WindowStyle Hidden -FilePath (Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe') -ArgumentList 'supervise.py','--open'}

