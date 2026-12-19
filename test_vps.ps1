# Test connection to VPS 139.180.188.15
$VPS_IP = "139.180.188.15"

Write-Host "Testing VPS Connection to $VPS_IP"
Write-Host ""

# Test Ping
Write-Host "[1] Pinging VPS..."
$ping = Test-Connection -ComputerName $VPS_IP -Count 2 -ErrorAction SilentlyContinue
if ($ping) {
    Write-Host "  OK - VPS is reachable"
} else {
    Write-Host "  FAILED - Cannot reach VPS"
}

Write-Host ""
Write-Host "Next: ssh root@$VPS_IP"
