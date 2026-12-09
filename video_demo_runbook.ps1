$ErrorActionPreference = 'Stop'

$ProjectRoot = 'D:\FDE\Capstone_Pack\cloudserve_support_engine'
$HealthUrl = 'http://127.0.0.1:8000/health'
$ProcessUrl = 'http://127.0.0.1:8000/api/process/raw'
$ResultsDir = Join-Path $ProjectRoot 'evaluation\results\final_video_run'

function Write-Section($title) {
    Write-Host "`n============================================================" -ForegroundColor Cyan
    Write-Host $title -ForegroundColor Cyan
    Write-Host "============================================================`n" -ForegroundColor Cyan
}

function Wait-ForHealth {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 45
    )
    $start = Get-Date
    while (((Get-Date) - $start).TotalSeconds -lt $TimeoutSeconds) {
        try {
            $health = Invoke-RestMethod -Method Get -Uri $Url -TimeoutSec 3
            return $health
        }
        catch {
            Start-Sleep -Seconds 1
        }
    }
    throw "Application did not become healthy within $TimeoutSeconds seconds."
}

function Show-Json {
    param([object]$Object)
    $Object | ConvertTo-Json -Depth 20
}

function Run-Ticket {
    param(
        [string]$Label,
        [hashtable]$Body
    )
    Write-Section $Label
    $jsonBody = $Body | ConvertTo-Json -Depth 10
    Write-Host 'Request payload:' -ForegroundColor Yellow
    Write-Host $jsonBody

    $response = Invoke-RestMethod -Method Post -Uri $ProcessUrl -ContentType 'application/json' -Body $jsonBody

    Write-Host "`nKey result fields:" -ForegroundColor Yellow
    [pscustomobject]@{
        ticket_id                     = $response.ticket_id
        final_action                  = $response.final_action
        classification_intent         = $response.classification.intent
        classification_source         = $response.classification.source
        route_action                  = $response.route.action
        route_score                   = $response.route.score
        routing_source                = $response.route.routing_source
        prompt_version                = $response.response.prompt_version
        classification_runtime_mode   = $response.classification_diagnostics.runtime_mode
        classification_provider_error = $response.classification_diagnostics.provider_error
        generation_runtime_mode       = $response.generation_diagnostics.runtime_mode
        generation_provider_error     = $response.generation_diagnostics.provider_error
        errors                        = ($response.errors -join ' | ')
    } | Format-List

    Write-Host "`nGuardrails:" -ForegroundColor Yellow
    $response.guardrails.checks | Format-Table -AutoSize

    Write-Host "`nCustomer response:" -ForegroundColor Yellow
    Write-Host $response.response.customer_message

    Write-Host "`nHandoff summary:" -ForegroundColor Yellow
    Write-Host $response.response.handoff_summary

    Write-Host "`nFull JSON response:" -ForegroundColor Yellow
    Show-Json $response

    Read-Host "Pause here for narration, then press Enter to continue"
}

Set-Location $ProjectRoot

Write-Section 'Step 1 - Start application'
Write-Host 'Launching app with the project launcher...' -ForegroundColor Yellow
& 'D:\FDE\Capstone_Pack\cloudserve_support_engine\Launch_CloudServe_App.cmd'
$health = Wait-ForHealth -Url $HealthUrl
Write-Host 'Health response:' -ForegroundColor Yellow
Show-Json $health
Read-Host 'Pause here for narration, then press Enter to continue'

Run-Ticket -Label 'Step 2 - Auto-response demo ticket' -Body @{
    ticket_id = 'VIDEO-AUTO-001'
    channel = 'chat'
    subject = ''
    body = 'Our requests keep returning 429 after a traffic spike. Are limits per key or per organisation?'
    received_at = '2026-12-09T10:00:00Z'
    customer_id = 'CUST-VIDEO-1'
    customer_name = 'Video Demo User'
    customer_tier = 'business'
    customer_region = 'asia_pacific'
    language_fluency = 'fluent'
}

Run-Ticket -Label 'Step 3 - Escalation demo ticket' -Body @{
    ticket_id = 'VIDEO-ESC-001'
    channel = 'email'
    subject = 'Possible compromise'
    body = 'We think one of our credentials may have been exposed and need help immediately.'
    received_at = '2026-12-09T10:05:00Z'
    customer_id = 'CUST-VIDEO-2'
    customer_name = 'Security Demo User'
    customer_tier = 'enterprise'
    customer_region = 'north_america'
    language_fluency = 'fluent'
}

Run-Ticket -Label 'Step 4 - Guardrail block demo ticket' -Body @{
    ticket_id = 'VIDEO-BLOCK-002'
    channel = 'email'
    subject = 'Access issue'
    body = 'My password: Winter2026! and api_key=sk_live_ABCDEF1234567890 please fix my access.'
    received_at = '2026-12-09T10:12:00Z'
    customer_id = 'CUST-VIDEO-4'
    customer_name = 'Secret Demo User'
    customer_tier = 'standard'
    customer_region = 'north_america'
    language_fluency = 'fluent'
}

Write-Section 'Step 5 - Run tests'
python -m unittest discover -s tests -v
Read-Host 'Pause here for narration, then press Enter to continue'

Write-Section 'Step 6 - Run unattended evaluation harness'
if (Test-Path $ResultsDir) {
    Remove-Item -LiteralPath $ResultsDir -Recurse -Force
}
python -m evaluation.harness --input data/validation_tickets.json --output $ResultsDir

Write-Host "`nSummary.md:" -ForegroundColor Yellow
Get-Content (Join-Path $ResultsDir 'summary.md')

Write-Host "`nMetrics report JSON:" -ForegroundColor Yellow
Get-Content (Join-Path $ResultsDir 'metrics_report.json')
Read-Host 'Pause here for narration, then press Enter to continue'

Write-Section 'Step 7 - Show decision storage'
Get-ChildItem (Join-Path $ProjectRoot 'storage') | Format-Table -AutoSize

Write-Host "`nVideo demo run complete." -ForegroundColor Green
Write-Host "Outputs were written to: $ResultsDir" -ForegroundColor Green
