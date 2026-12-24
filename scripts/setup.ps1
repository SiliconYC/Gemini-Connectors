# Windows PowerShell 5.1 / PowerShell 7
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot 'bootstrap.py'
if (!$args.Count) { $args = @('init') }
foreach ($candidate in @('py.exe', 'python.exe', 'python3.exe')) {
    $app = Get-Command $candidate -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$app -or $app.Source -like '*\WindowsApps\*') { continue }
    $opts = @()
    if ($candidate -eq 'py.exe') { $opts = @('-3') }
    & $app.Source @opts -I -c 'import sys;sys.exit(sys.version_info < (3,11))'
    if ($LASTEXITCODE -eq 0) {
        & $app.Source @opts -I -B -X utf8 $entry @args
        exit $LASTEXITCODE
    }
}
throw 'Install Python 3.11+ with the Python launcher from https://www.python.org/downloads/ and retry.'
