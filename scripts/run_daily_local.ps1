<#
    Local stand-in for the GitHub Actions workflow (.github/workflows/daily.yml).
    Does the same steps on this machine: pipeline, commit to main, approval PR, email.
    Run by the Windows scheduled task registered with register_local_task.ps1.
    Needs a .env in the project root (copy .env.example) with the same keys as the GitHub secrets.
    Once GitHub Actions works again, remove the task so the two do not both run:
        Unregister-ScheduledTask -TaskName "Games in Education Lit Review" -Confirm:$false
#>
$ErrorActionPreference = "Continue"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root
New-Item -ItemType Directory -Force (Join-Path $Root "logs") | Out-Null
Start-Transcript -Path (Join-Path $Root ("logs\local_task_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))) -Append | Out-Null

# The D: drive does not record file ownership, so git needs an exception (process-local, no global config change).
$env:GIT_CONFIG_COUNT = "1"
$env:GIT_CONFIG_KEY_0 = "safe.directory"
$env:GIT_CONFIG_VALUE_0 = ($Root -replace '\', '/')
$env:GITHUB_REPOSITORY = "sndxs/automatic-lit-review-games-in-education"   # lets the email include repo/PDF links
$env:PYTHONIOENCODING = "utf-8"
$Bash = "C:\Program Files\Git\bin\bash.exe"

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Write-Warning ".env not found: no ANTHROPIC_API_KEY or Gmail settings, so no papers will be read and no email sent."
}

git switch main
git pull --rebase origin main

python main.py
if ($LASTEXITCODE -ne 0) {
    python notifier.py --failure
    Stop-Transcript | Out-Null
    exit 1
}

git add data literature_review_interim.tex literature_review_interim.pdf
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    $msg = python scripts/commit_msg.py
    git commit -m "$msg"
    git pull --rebase origin main
    git push origin main
} else {
    Write-Host "Nothing to commit."
}

$env:PR_URL = (& $Bash scripts/prepare_pr.sh | Select-Object -Last 1)
Write-Host "Approval PR: $env:PR_URL"
git switch main

python notifier.py
Stop-Transcript | Out-Null
