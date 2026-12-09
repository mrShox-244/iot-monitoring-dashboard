# Build the Jenkins image (with Python, pytest and the Docker CLI), start it,
# and print the initial admin password. Run from the jenkins/ folder.

docker build -f Dockerfile.jenkins -t jenkins-iot:latest .
docker rm -f jenkins-iot 2>$null
docker run -d --name jenkins-iot -u root `
    -p 8080:8080 -p 50000:50000 `
    -v jenkins_home:/var/jenkins_home `
    -v /var/run/docker.sock:/var/run/docker.sock `
    jenkins-iot:latest

Start-Sleep -Seconds 20
docker exec jenkins-iot cat /var/jenkins_home/secrets/initialAdminPassword
