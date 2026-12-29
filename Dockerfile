FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY run.py ./
COPY backend ./backend
COPY frontend ./frontend

# Create persistent mount target for SQLite DB & GTFS feed
RUN mkdir -p /data

EXPOSE 8080

CMD ["python", "backend/scripts/start.py"]
