FROM mcr.microsoft.com/playwright/python:v1.49.0-jammy
RUN useradd -m -u 1001 harness || true
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=harness:harness harness harness
COPY --chown=harness:harness dashboard dashboard
COPY --chown=harness:harness fixtures fixtures
COPY --chown=harness:harness skills_catalog skills_catalog
RUN mkdir -p workspace && chown -R harness:harness /srv
USER harness
ENV HARNESS_DATA=/srv/workspace
EXPOSE 8300
CMD ["uvicorn", "harness.server:app", "--host", "0.0.0.0", "--port", "8300"]
