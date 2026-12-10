pipeline {
    agent any

    triggers {
        // Task 7: poll GitHub every ~2 minutes and build on new commits.
        // (A webhook would need Jenkins to be reachable from the internet.)
        pollSCM('H/2 * * * *')
    }

    stages {
        stage('Checkout') {
            steps {
                git branch: 'main', url: 'https://github.com/mrShox-244/iot-monitoring-dashboard.git'
            }
        }
        stage('Install Dependencies') {
            steps {
                sh 'pip install --break-system-packages -r requirements.txt pytest'
            }
        }
        stage('Validate Python Syntax') {
            steps {
                // every .py file, so it works for test_app.py and tests/test_app.py
                sh 'find . -name "*.py" -not -path "./.git/*" | xargs python3 -m py_compile'
            }
        }
        stage('Run Unit Tests') {
            steps {
                sh 'pytest -v'
            }
        }
        stage('Build Docker Image') {
            steps {
                sh 'docker build -t iot-dashboard:latest .'
            }
        }
        stage('Deploy Container') {
            steps {
                sh '''
                docker rm -f iot-dashboard || true
                docker run -d --name iot-dashboard --restart unless-stopped -p 5000:5000 iot-dashboard:latest
                '''
            }
        }
        stage('Verify Availability') {
            steps {
                // up to 10 attempts, 3 s apart, instead of one fixed sleep
                sh '''
                for i in $(seq 1 10); do
                    if python3 -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://host.docker.internal:5000', timeout=5).status == 200 else 1)"; then
                        echo "Dashboard is available"
                        exit 0
                    fi
                    sleep 3
                done
                echo "Dashboard did not respond"
                exit 1
                '''
            }
        }
    }
}
