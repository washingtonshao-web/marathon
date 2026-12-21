[CmdletBinding()]
param([switch]$Uninstall, [switch]$Check, [string]$Profile, [switch]$ReplaceDeAi)
$ErrorActionPreference = 'Stop'
$pythonCommand = $null
$pythonArgs = @()
foreach ($candidate in @('python', 'py', 'python3')) {
    # Only an executable on PATH can be launched via .Source. Do not scan
    # PowerShell modules for a missing interpreter on a clean machine.
    $command = Get-Command -CommandType Application -Name $candidate -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $command) { continue }
    $prefix = @()
    if ($candidate -eq 'py') { $prefix = @('-3') }
    # A stub that prints to stderr (the Microsoft Store python3 alias) throws under 'Stop': try the next candidate.
    $ok = $false
    try {
        & $command.Source @prefix -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>$null
        $ok = ($LASTEXITCODE -eq 0)
    } catch { $ok = $false }
    if ($ok) {
        $pythonCommand = $command.Source
        $pythonArgs = $prefix
        break
    }
}
if (-not $pythonCommand) {
    Write-Host 'Python 3.10 or newer is required. Install it from https://www.python.org/downloads/ and run this installer again.'
    exit 1
}
$script = Join-Path $PSScriptRoot 'install.py'
$options = @()
if ($Uninstall) { $options += '--uninstall' }
if ($Check) { $options += '--check' }
if ($Profile) { $options += @('--profile', $Profile) }
if ($ReplaceDeAi) { $options += '--replace-de-ai' }
& $pythonCommand @pythonArgs $script @options
exit $LASTEXITCODE
