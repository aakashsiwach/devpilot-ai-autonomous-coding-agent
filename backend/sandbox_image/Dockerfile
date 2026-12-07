FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1 \
    PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir "pytest>=8,<9" \
    && useradd --no-create-home --uid 10001 --shell /usr/sbin/nologin sandbox
COPY entrypoint.py run_tests.py /opt/devpilot/
RUN chmod 0555 /opt/devpilot/entrypoint.py /opt/devpilot/run_tests.py
USER 10001:10001
WORKDIR /workspace
CMD ["python", "/opt/devpilot/entrypoint.py"]
