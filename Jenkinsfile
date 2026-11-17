// zt-gate-heal pipeline: test -> build -> scan gate -> SBOM -> push -> sign + attest -> verify -> deploy.
// Rules: secrets only via env-bound credentials + Vault, never Groovy-interpolated;
// every sh step is single-quoted; secrets live in $CI_SECRETS, wiped in post { always }.

def timed(String name, Closure body) {
  long t0 = System.currentTimeMillis()
  try {
    body()
    emitStage(name, 'success', t0)
  } catch (err) {
    emitStage(name, 'failure', t0)
    throw err
  }
}

def emitStage(String name, String outcome, long t0) {
  long ms = System.currentTimeMillis() - t0
  withEnv(["EV_STAGE=${name}", "EV_OUTCOME=${outcome}", "EV_MS=${ms}"]) {
    sh(label: "event: stage ${name}", script: '''
      scripts/ci/emit-event.sh stage_end "$EV_OUTCOME" "stage $EV_STAGE $EV_OUTCOME" \
        "$(jq -cn --arg s "$EV_STAGE" --argjson ms "$EV_MS" '{stage: {name: $s}, event: {duration_ms: $ms}}')"
    ''')
  }
}

pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'MINUTES')
    buildDiscarder(logRotator(numToKeepStr: '30'))
  }
  environment {
    VAULT_ROLE_ID   = credentials('vault-role-id')
    VAULT_SECRET_ID = credentials('vault-secret-id')
    CI_SECRETS      = "${env.WORKSPACE}@tmp/secrets"
    DOCKER_CONFIG   = "${env.WORKSPACE}@tmp/secrets/docker"
    ANSIBLE_CONFIG  = "${env.WORKSPACE}/ansible/ansible.cfg"
  }

  stages {
    stage('Checkout') {
      steps {
        script {
          env.SHORT_SHA  = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim()
          env.BRANCH     = (env.GIT_BRANCH ?: 'unknown').replaceFirst('^origin/', '')
          env.IS_MAIN    = env.BRANCH == 'main' ? 'true' : 'false'
          env.IS_AUTOFIX = env.BRANCH.startsWith('autofix/') ? 'true' : 'false'
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.BRANCH}@${env.SHORT_SHA}"
        }
        sh '''
          install -d -m 700 "$CI_SECRETS"
          scripts/ci/github-status.sh pending "Pipeline running"
          scripts/ci/emit-event.sh stage_start unknown "pipeline started for $BRANCH@$SHORT_SHA"
        '''
      }
    }

    stage('Unit tests') {
      steps {
        script {
          timed('unit-tests') {
            sh '''
              python3 -m venv .ci-venv
              .ci-venv/bin/pip install -q --disable-pip-version-check -r app/requirements-dev.txt
              mkdir -p reports
              cd app && ../.ci-venv/bin/python -m pytest -q --junitxml=../reports/junit-app.xml
            '''
          }
        }
      }
      post { always { junit allowEmptyResults: true, testResults: 'reports/*.xml' } }
    }

    stage('Build image') {
      steps {
        script {
          timed('build') {
            sh 'docker build --pull -t "$IMAGE_REPO:$SHORT_SHA" --build-arg GIT_SHA="$SHORT_SHA" app/'
          }
        }
      }
    }

    stage('Scan (Trivy gate)') {
      steps {
        script {
          timed('scan') {
            try {
              sh 'scripts/ci/scan-image.sh'
            } finally {
              archiveArtifacts artifacts: 'trivy.json, scan-summary.json', allowEmptyArchive: true
              sh '''
                [ -f scan-summary.json ] && scripts/ci/emit-event.sh scan_result \
                  "$(jq -r 'if .critical > 0 then "failure" else "success" end' scan-summary.json)" \
                  "trivy: $(jq -r '"critical=\\(.critical) high=\\(.high)"' scan-summary.json)" \
                  "$(jq -c '{scan: {critical, high}, event: {dataset: "security"}}' scan-summary.json)" || true
              '''
            }
          }
        }
      }
    }

    stage('SBOM (Syft)') {
      steps {
        script {
          timed('sbom') {
            sh 'scripts/ci/sbom.sh'
            archiveArtifacts artifacts: 'sbom.spdx.json'
          }
        }
      }
    }

    stage('Push') {
      when { expression { env.IS_MAIN == 'true' } }
      steps {
        script {
          timed('push') {
            sh '''
              scripts/ci/docker-login.sh
              scripts/ci/push-image.sh
            '''
            env.IMAGE_REF = readFile('image-ref.txt').trim()
          }
        }
      }
    }

    stage('Sign + attest (Cosign)') {
      when { expression { env.IS_MAIN == 'true' } }
      steps {
        script {
          timed('sign') {
            sh '''
              scripts/ci/sign-attest.sh
              scripts/ci/emit-event.sh image_signed success "signed + attested $IMAGE_REF" \
                "$(jq -c '{scan: {critical, high}}' scan-summary.json)"
            '''
          }
        }
      }
    }

    stage('Pre-flight verify') {
      when { expression { env.IS_MAIN == 'true' } }
      steps {
        script {
          timed('verify') {
            sh 'scripts/ci/verify-image.sh'
          }
        }
      }
    }

    stage('Deploy') {
      when { expression { env.IS_MAIN == 'true' } }
      steps {
        script {
          timed('deploy') {
            sh '''
              cd ansible
              ansible-playbook playbooks/deploy.yml \
                -e image_ref="$IMAGE_REF" -e app_version="$SHORT_SHA" \
                -e app_deploy_kubeconfig="$DEPLOYER_KUBECONFIG"
            '''
          }
        }
      }
    }

    stage('Smoke test') {
      when { expression { env.IS_MAIN == 'true' } }
      steps {
        script {
          timed('smoke-test') {
            sh 'scripts/ci/smoke-test.sh'
          }
        }
      }
    }
  }

  post {
    success {
      sh '''
        scripts/ci/github-status.sh success "Build, tests and gate passed" || true
        scripts/ci/emit-event.sh build_result success "pipeline succeeded for $BRANCH@$SHORT_SHA"
        if [ "$IS_MAIN" = "true" ]; then
          scripts/ci/emit-event.sh rollout_complete success "deployed ${IMAGE_REF:-?}"
        fi
      '''
    }
    unsuccessful {
      sh '''
        scripts/ci/github-status.sh failure "Pipeline failed (see Jenkins)" || true
        scripts/ci/emit-event.sh build_result failure "pipeline failed for ${BRANCH:-?}@${SHORT_SHA:-?}"
      '''
    }
    cleanup {
      // Runs after every other post condition: wipe per-build secrets and scratch files.
      sh 'rm -rf "$CI_SECRETS" .ci-venv push.log trivy.json scan-summary.json sbom.spdx.json'
    }
  }
}
