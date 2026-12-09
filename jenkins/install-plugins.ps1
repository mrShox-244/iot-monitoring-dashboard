# Pipeline plugins, only needed if the setup wizard did not install them.
# This is the last variant from the troubleshooting notes (removes *.disabled
# plugins and installs the latest versions). Earlier attempts were omitted.

docker exec jenkins-iot sh -c "rm -f /var/jenkins_home/plugins/*.disabled && jenkins-plugin-cli -d /var/jenkins_home/plugins --latest --plugins workflow-aggregator pipeline-model-definition pipeline-stage-view"
docker restart jenkins-iot
Start-Sleep -Seconds 25
docker logs jenkins-iot 2>&1 | Select-String -Pattern "Failed|SEVERE|pipeline-model|fully up"
