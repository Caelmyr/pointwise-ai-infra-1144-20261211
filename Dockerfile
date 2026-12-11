FROM python:3.11-slim
WORKDIR /app
COPY src /app/src
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 23341
CMD ["python", "-m", "railbeam", "--ledger", "/state/rail.sqlite3", "serve", "--host", "0.0.0.0"]
