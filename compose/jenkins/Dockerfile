# Jenkins controller with the CI toolchain baked in. Build context: repo root (see .dockerignore).
FROM docker.io/jenkins/jenkins:2.580.2-lts-jdk21

USER root
ARG DOCKER_CLI_VERSION=29.9.2
ARG DOCKER_CLI_SHA256=9ac225999fd5e863f7694c728ef23d480616b1e5639328fa309befd4243d69eb
ARG BUILDX_VERSION=0.38.1
ARG BUILDX_SHA256=e25d5cd675092bb5d1d03632fdc46cdf3fede7b514dc5f023a105e00d3ce5ad4
ARG KUBECTL_VERSION=v1.35.0
ARG KUBECTL_SHA256=a2e984a18a0c063279d692533031c1eff93a262afcc0afdc517375432d060989
ARG VAULT_VERSION=2.2.1
ARG VAULT_SHA256=079435de8ff146bdec4cdbe3be71d672ef4e59e4df6af0f2dba672e71be21a68
ARG TRIVY_VERSION=0.76.1
ARG TRIVY_SHA256=c7cbe3137fb8a48a17574bede3dd6beb16742d1e9772929940fc90082c39d9c0
ARG SYFT_VERSION=1.56.0
ARG SYFT_SHA256=1c2493cfcf52d3367d6cb25780d9190c111c2219c34c820574c43e8bae15c528
# Cosign pinned to the version Kyverno v1.19.2 is built against (sigstore/cosign/v3 v3.1.2).
ARG COSIGN_VERSION=3.1.2
ARG COSIGN_SHA256=f7622ed3cf22e55e1ae6377c080979ff77a22da9981c11df222a2e444991e7cf

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv jq unzip curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Docker CLI (static) + buildx plugin; the daemon is the host's (socket mounted).
RUN set -eux; cd /tmp \
 && curl -fsSLo docker.tgz "https://download.docker.com/linux/static/stable/x86_64/docker-${DOCKER_CLI_VERSION}.tgz" \
 && echo "${DOCKER_CLI_SHA256}  docker.tgz" | sha256sum -c - \
 && tar -xzf docker.tgz docker/docker && install -m 0755 docker/docker /usr/local/bin/docker && rm -rf docker docker.tgz \
 && mkdir -p /usr/local/lib/docker/cli-plugins \
 && curl -fsSLo /usr/local/lib/docker/cli-plugins/docker-buildx "https://github.com/docker/buildx/releases/download/v${BUILDX_VERSION}/buildx-v${BUILDX_VERSION}.linux-amd64" \
 && echo "${BUILDX_SHA256}  /usr/local/lib/docker/cli-plugins/docker-buildx" | sha256sum -c - \
 && chmod 0755 /usr/local/lib/docker/cli-plugins/docker-buildx

# kubectl + vault CLI
RUN set -eux; cd /tmp \
 && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
 && echo "${KUBECTL_SHA256}  /usr/local/bin/kubectl" | sha256sum -c - && chmod 0755 /usr/local/bin/kubectl \
 && curl -fsSLo vault.zip "https://releases.hashicorp.com/vault/${VAULT_VERSION}/vault_${VAULT_VERSION}_linux_amd64.zip" \
 && echo "${VAULT_SHA256}  vault.zip" | sha256sum -c - \
 && unzip -q vault.zip vault -d /usr/local/bin && rm vault.zip

# Supply-chain tools: Trivy (scan), Syft (SBOM), Cosign (sign/attest/verify)
RUN set -eux; cd /tmp \
 && curl -fsSLo trivy.tgz "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" \
 && echo "${TRIVY_SHA256}  trivy.tgz" | sha256sum -c - && tar -xzf trivy.tgz trivy && install -m 0755 trivy /usr/local/bin/trivy \
 && curl -fsSLo syft.tgz "https://github.com/anchore/syft/releases/download/v${SYFT_VERSION}/syft_${SYFT_VERSION}_linux_amd64.tar.gz" \
 && echo "${SYFT_SHA256}  syft.tgz" | sha256sum -c - && tar -xzf syft.tgz syft && install -m 0755 syft /usr/local/bin/syft \
 && curl -fsSLo /usr/local/bin/cosign "https://github.com/sigstore/cosign/releases/download/v${COSIGN_VERSION}/cosign-linux-amd64" \
 && echo "${COSIGN_SHA256}  /usr/local/bin/cosign" | sha256sum -c - && chmod 0755 /usr/local/bin/cosign \
 && rm -f trivy trivy.tgz syft syft.tgz

# Ansible + kubernetes client in a venv; collections pinned by ansible/requirements.yml
COPY ansible/requirements.yml /tmp/requirements.yml
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir ansible-core==2.21.6 kubernetes==37.0.1 \
 && /opt/venv/bin/ansible-galaxy collection install -r /tmp/requirements.yml -p /usr/share/ansible/collections \
 && rm /tmp/requirements.yml
ENV PATH=/opt/venv/bin:$PATH \
    ANSIBLE_COLLECTIONS_PATH=/usr/share/ansible/collections \
    ANSIBLE_FORCE_COLOR=0

USER jenkins
COPY compose/jenkins/plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
ENV JAVA_OPTS="-Djenkins.install.runSetupWizard=false -Xmx768m" \
    CASC_JENKINS_CONFIG=/var/jenkins_casc
