FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home app \
    && install -d -o app -g app /app/.ruff_cache /app/.pytest_cache
COPY . .
USER app
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
