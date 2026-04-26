FROM python:3.12-slim

WORKDIR /app

# Системные зависимости
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Python-зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Код проекта
COPY . .

# Директории
RUN mkdir -p logs /data

# По умолчанию запускаем бота.
# Для авторизации запусти: python auth.py
CMD ["python", "main.py"]
