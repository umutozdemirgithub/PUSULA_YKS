# Run from a fresh copy, isolated from the regular app environment.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$qa = Join-Path (Get-Location) '.venv-acceptance'
if (Test-Path $qa) { throw 'Remove the previous .venv-acceptance directory before a clean acceptance run.' }
function Invoke-Checked($Exe, [string[]]$ArgList) {
    & $Exe @ArgList
    if ($LASTEXITCODE -ne 0) { throw "Acceptance command failed ($LASTEXITCODE): $Exe $ArgList" }
}
Invoke-Checked 'py' @('-3.13','-m','venv',$qa)
$python = Join-Path $qa 'Scripts\python.exe'
Invoke-Checked $python @('qa/dependency_lock.py','install','qa')
Invoke-Checked $python @('-m','pip','check')
Invoke-Checked $python @('qa/verify_dependencies.py','requirements-qa.txt')
Invoke-Checked $python @('-m','pytest','-q','tests','../distribution/tests')
Invoke-Checked $python @('-m','playwright','install','chromium')
Invoke-Checked $python @('qa/five_student_acceptance.py')
Invoke-Checked $python @('qa/browser_dom_smoke.py')
Invoke-Checked $python @('qa/professional_v10_dom.py')
Invoke-Checked $python @('qa/professional_v10_browser.py')
Invoke-Checked $python @('qa/check_js_syntax.py')
Invoke-Checked $python @('qa/ux_acceptance.py')
Invoke-Checked $python @('qa/api_http_e2e.py')
Invoke-Checked $python @('qa/tls_local_e2e.py')
Invoke-Checked $python @('qa/browser_http_smoke.py')
Invoke-Checked $python @('qa/outbox_browser.py')
foreach ($name in @('outbox','outbox_idb','shell_cache','vault_renew','offline_milestones')) { Invoke-Checked 'node' @("qa/${name}_test.cjs") }
Write-Host 'Clean backend/web acceptance passed. Native device and production acceptance remain separate.'
