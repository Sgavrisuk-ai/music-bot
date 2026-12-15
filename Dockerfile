FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN chmod +x entrypoint.sh && useradd --create-home appuser && chown -R appuser /app
USER appuser

# PORT задає хостинг (Render); локально за замовчуванням 8080
EXPOSE 8080

ENTRYPOINT ["./entrypoint.sh"]
