param(
    [ValidateRange(1, 53190)]
    [int]$Count = 8
)

$ErrorActionPreference = 'Stop'

$shell = (Get-Command powershell.exe -CommandType Application).Source
$uvx = (Get-Command uvx.exe -CommandType Application).Source.Replace("'", "''")

foreach ($port in 12346..(12345 + $Count)) {
    $title = '{0:D2}' -f ($port % 100)
    $command = "`$Host.UI.RawUI.WindowTitle = '$title'; & '$uvx' balatrobot serve --headless --fast --port $port"
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    Start-Process -FilePath $shell -ArgumentList '-NoExit', '-EncodedCommand', $encoded
    Start-Sleep -Seconds 5
}
