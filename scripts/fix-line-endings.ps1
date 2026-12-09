# Remove UTF-8 BOM, convert CRLF -> LF, commit and push one file.
# Jenkins fails to parse a Jenkinsfile that starts with a BOM.
# Usage: .\scripts\fix-line-endings.ps1 -File Jenkinsfile
param(
    [Parameter(Mandatory)][string]$File,
    [string]$Message = "Remove UTF-8 BOM and normalize LF in $File"
)

$path = Join-Path $PWD $File
$content = (Get-Content -Raw $path) -replace "`r`n", "`n"
[System.IO.File]::WriteAllText($path, $content, (New-Object System.Text.UTF8Encoding $false))

git add $File
git commit -m $Message
git push origin main
