FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py examples.json ./
COPY model model
COPY static static
CMD ["sh", "-c", "gunicorn -b 0.0.0.0:${PORT:-8000} --workers 2 --timeout 60 app:app"]
