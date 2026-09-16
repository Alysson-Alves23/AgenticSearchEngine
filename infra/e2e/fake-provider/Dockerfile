FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY infra/e2e/fake-provider/server.py /app/server.py

EXPOSE 8088
CMD ["python", "/app/server.py"]
