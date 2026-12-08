FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1 \
    PIP_NO_CACHE_DIR=1 \
    npm_config_update_notifier=false \
    npm_config_fund=false \
    npm_config_audit=false \
    BUNDLE_FROZEN=true \
    GRADLE_USER_HOME=/tmp/.gradle

# Pin the Gradle release and verify its upstream SHA-256. The execution container
# is offline; this network is used only while building the immutable sandbox image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates curl unzip nodejs npm openjdk-17-jdk-headless maven ruby-full ruby-bundler \
    && rm -rf /var/lib/apt/lists/* \
    && curl --fail --silent --show-error --location \
       https://services.gradle.org/distributions/gradle-9.9.1-bin.zip \
       --output /tmp/gradle-9.9.1-bin.zip \
    && echo "d8a18a7a841dd5df825d35a685fad6f2d7f12ac0c280e57b67c27b4a520ba228  /tmp/gradle-9.9.1-bin.zip" \
       | sha256sum --check --status \
    && unzip -q /tmp/gradle-9.9.1-bin.zip -d /opt \
    && ln -s /opt/gradle-9.9.1/bin/gradle /usr/local/bin/gradle \
    && rm -f /tmp/gradle-9.9.1-bin.zip \
    && pip install --no-cache-dir "pytest==8.4.2" \
    && npm install --global --no-audit --no-fund "tsx==4.19.2" "typescript==5.7.3" \
    && useradd --no-create-home --uid 10001 --shell /usr/sbin/nologin sandbox

COPY entrypoint.py run_tests.py /opt/devpilot/
RUN chmod 0555 /opt/devpilot/entrypoint.py /opt/devpilot/run_tests.py

USER 10001:10001
WORKDIR /workspace
CMD ["python", "/opt/devpilot/entrypoint.py"]
