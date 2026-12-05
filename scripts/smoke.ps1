param(
    [string]$BaseUrl = "http://127.0.0.1:8000"
)

$ErrorActionPreference = "Stop"

Write-Host "Checking $BaseUrl endpoints..."
$health = Invoke-RestMethod -Uri "$BaseUrl/health" -Method Get
Write-Host "Health: $($health | ConvertTo-Json -Compress)"
if ($health.database_ok -ne $true) { throw "Health database_ok is not true" }

$docsResp = Invoke-WebRequest -Uri "$BaseUrl/docs" -UseBasicParsing
if ($docsResp.StatusCode -ne 200) { throw "/docs failed with $($docsResp.StatusCode)" }

$rootResp = Invoke-WebRequest -Uri "$BaseUrl/" -UseBasicParsing
if ($rootResp.StatusCode -ne 200) { throw "/ failed with $($rootResp.StatusCode)" }

$cssResp = Invoke-WebRequest -Uri "$BaseUrl/static/css/stitch.css" -UseBasicParsing
if ($cssResp.StatusCode -ne 200) { throw "static css failed with $($cssResp.StatusCode)" }

$suffix = [System.Guid]::NewGuid().ToString("N").Substring(0, 8)
$email = "smoke_$suffix@campus.edu"
$pass = "SmokePass!2026"

$reg = Invoke-RestMethod -Uri "$BaseUrl/auth/register" -Method Post -ContentType "application/json" -Body (@{
    email = $email
    full_name = "Smoke Tester"
    password = $pass
    campus = "IIT North Campus"
} | ConvertTo-Json)

$login = Invoke-RestMethod -Uri "$BaseUrl/auth/login" -Method Post -ContentType "application/json" -Body (@{
    email = $email
    password = $pass
} | ConvertTo-Json)

if (-not $login.access_token) { throw "Login did not return access_token" }
Write-Host "Smoke check PASSED for $email"
