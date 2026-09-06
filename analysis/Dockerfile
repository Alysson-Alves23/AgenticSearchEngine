FROM python:3.13-slim
WORKDIR /app
COPY analysis/pyproject.toml analysis/requirements.txt ./
COPY analysis/src/ src/
COPY analysis/alembic.ini ./
COPY analysis/migrations/ migrations/
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && python -m pip install --no-cache-dir .
USER 10001:10001
# O módulo ainda não tem serviço ou CLI. A imagem disponibiliza o pacote Python.
CMD ["python"]
