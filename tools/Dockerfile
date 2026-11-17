# ztools: exporter + patcher. Clean base (0 fixable HIGH/CRITICAL on 2026-11-17).
FROM python:3.12.16-slim-bookworm@sha256:0f086103b026048cc50cb5da25ec435c023c5241a83fc44daea593377abc61c4
ARG TRIVY_VERSION=0.76.1
ARG TRIVY_SHA256=c7cbe3137fb8a48a17574bede3dd6beb16742d1e9772929940fc90082c39d9c0
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN set -eux; apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSLo /tmp/trivy.tgz "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" \
 && echo "${TRIVY_SHA256}  /tmp/trivy.tgz" | sha256sum -c - \
 && tar -xzf /tmp/trivy.tgz -C /usr/local/bin trivy && rm /tmp/trivy.tgz
WORKDIR /src
COPY pyproject.toml ./
COPY ztools ./ztools
RUN pip install --no-cache-dir . && rm -rf /src
RUN useradd --uid 10002 --user-group --create-home --shell /usr/sbin/nologin ztools \
 && mkdir -p /state && chmod 1777 /state
USER 10002:10002
WORKDIR /home/ztools
ENTRYPOINT ["ztools"]
