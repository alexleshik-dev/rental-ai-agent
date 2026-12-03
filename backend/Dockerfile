FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Собранную статику кабинета кладём в образ.
# Если её нет, сервер отдаёт только API и подсказывает команду сборки.
COPY static ./static

EXPOSE 8080

CMD ["python", "-m", "app.main"]
