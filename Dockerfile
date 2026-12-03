# Stage 1: build the React frontend
FROM node:20-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Flask serves the API and the built frontend under /lotwise/
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py examples.json ./
COPY model model
COPY --from=web /web/dist frontend/dist
CMD ["sh", "-c", "gunicorn -b 0.0.0.0:${PORT:-8000} --workers 2 --timeout 60 app:app"]
