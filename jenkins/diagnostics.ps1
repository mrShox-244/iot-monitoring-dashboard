# Read Jenkins build logs and inspect the deployed container.
# Usage:  .\diagnostics.ps1                 (last failed build)
#         .\diagnostics.ps1 -Build 6        (build number 6)
param([string]$Build = "lastFailedBuild")

$job = "/var/jenkins_home/jobs/iot-monitoring-dashboard/builds/$Build/log"

Write-Host "=== Jenkins log ($Build), Java stack frames hidden ==="
docker exec jenkins-iot grep -v "^\s*at " $job

Write-Host "`n=== Containers ==="
docker ps -a

Write-Host "`n=== iot-dashboard logs ==="
docker logs --tail 30 iot-dashboard
