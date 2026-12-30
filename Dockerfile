# Diagno - container for hosting (Render, or any Docker host)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MPLBACKEND=Agg
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Train the AI during the build, so the server starts quickly and the model matches this exact environment
RUN python -m ml.train_model

# Production switch: the app now refuses to start without DIAGNO_SECRET and DIAGNO_ADMIN_PASSWORD
ENV DIAGNO_ENV=production

EXPOSE 10000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --proxy-headers --forwarded-allow-ips='*'"]
