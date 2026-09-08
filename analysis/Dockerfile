FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY analysis/pyproject.toml ./
COPY analysis/src/ src/
COPY analysis/alembic.ini ./
COPY analysis/migrations/ migrations/
COPY analysis/sql/ sql/
RUN python -m pip install --no-cache-dir .
USER 10001:10001
EXPOSE 8090
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
    CMD ["python", "-m", "agent_visibility_analysis.api.healthcheck"]
CMD ["python", "-m", "agent_visibility_analysis.api"]
