$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$programs = [Environment]::GetFolderPath('Programs')
$root = Join-Path $env:LOCALAPPDATA 'PersonaAgent'
if (!$programs -or !(Test-Path -LiteralPath $programs -PathType Container)) {
    throw 'The current Windows user has no Start menu Programs folder.'
}
if (!(Test-Path -LiteralPath (Join-Path $root 'Start-Persona.ps1') -PathType Leaf)) {
    throw "The Persona pilot launch helper was not found under $root. Run this from WSL as the Windows user who installed Persona."
}

$launch = @'
$ErrorActionPreference = 'Stop';
try {
    if (!(Get-ExecutionPolicy -List | Where-Object { $_.ExecutionPolicy -ne 'Undefined' })) {
        Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned -Force;
    };
    & (Join-Path $env:LOCALAPPDATA 'PersonaAgent\Start-Persona.ps1');
} catch {
    Add-Type -AssemblyName System.Windows.Forms;
    [void][System.Windows.Forms.MessageBox]::Show($_.Exception.Message, 'Could not open Persona');
    exit 1;
}
'@
$target = Join-Path $PSHOME 'powershell.exe'
# WScript.Shell truncates long argument strings. Keep this command short and verify the saved copy.
$arguments = '-NoLogo -NoProfile -WindowStyle Hidden -Command "' + ($launch -replace '\s*\r?\n\s*', ' ') + '"'
$destination = Join-Path $programs 'Persona.lnk'
$shell = New-Object -ComObject WScript.Shell

if (Test-Path -LiteralPath $destination) {
    if (Test-Path -LiteralPath $destination -PathType Leaf) {
        $existing = $shell.CreateShortcut($destination)
        if ($existing.TargetPath -eq $target -and $existing.Arguments -ceq $arguments) {
            Write-Output "Already installed: $destination"
            exit 0
        }
    }
    throw "A different entry exists at $destination. Nothing was overwritten."
}

# File.Move never overwrites a shortcut created between the check and the move.
$draft = Join-Path $programs ('.persona-' + [Guid]::NewGuid().ToString('N') + '.lnk')
try {
    $shortcut = $shell.CreateShortcut($draft)
    $shortcut.TargetPath = $target
    $shortcut.Arguments = $arguments
    $shortcut.Description = 'Start the local Persona desktop companion'
    $shortcut.Save()
    $saved = $shell.CreateShortcut($draft)
    if ($saved.TargetPath -ne $target -or $saved.Arguments -cne $arguments) {
        throw 'Windows did not preserve the Persona shortcut target or arguments.'
    }
    [IO.File]::Move($draft, $destination)
} finally {
    if (Test-Path -LiteralPath $draft) { Remove-Item -LiteralPath $draft }
}
Write-Output "Installed: $destination"
