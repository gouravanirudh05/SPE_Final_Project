ARG BASE_IMAGE=python:3.12.16-slim-bookworm@sha256:0f086103b026048cc50cb5da25ec435c023c5241a83fc44daea593377abc61c4
# Line 1 above is edited by the patcher bot (base image bump). Keep it a single ARG line.

# ---- build stage: install dependencies into an isolated venv ----
FROM ${BASE_IMAGE} AS build
# Explicit root: some bases (e.g. Chainguard) default to a non-root user.
USER 0
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
COPY requirements.txt /tmp/requirements.txt
RUN /opt/venv/bin/pip install --require-virtualenv -r /tmp/requirements.txt \
 && /opt/venv/bin/pip uninstall -y --require-virtualenv setuptools pip  # no build tools at runtime

# ---- runtime stage: no build tools, non-root ----
FROM ${BASE_IMAGE}
ARG GIT_SHA=dev
ENV APP_VERSION=${GIT_SHA} \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/venv/bin:$PATH
# Numeric non-root user: works on any base (Debian or Wolfi) without useradd/adduser.
COPY --from=build /opt/venv /opt/venv
COPY src/ /app/
WORKDIR /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz').status==200 else 1)"]
# Explicit entrypoint: some bases (e.g. Chainguard) set ENTRYPOINT to python.
ENTRYPOINT ["gunicorn"]
CMD ["--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2", \
     "--worker-tmp-dir", "/dev/shm", "--no-control-socket", "--log-level", "warning", "--graceful-timeout", "20", "app:app"]
