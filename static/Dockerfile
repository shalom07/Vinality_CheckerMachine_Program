# Dockerfile - production image for machine_server
FROM python:3.11-slim

# Prevent Python from writing pyc files and ensure stdout/stderr are unbuffered
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=5000

WORKDIR /app

# system deps for eventlet wheel if needed (kept minimal)
RUN apt-get update && apt-get install -y --no-install-recommends build-essential gcc libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# copy app
COPY . /app

# install python deps
RUN pip install --upgrade pip
RUN pip install -r requirements.txt

# create log dir (so systemd users or docker can mount if desired)
RUN mkdir -p /var/log && touch /var/log/machine_server.log

EXPOSE 5000

# run as non-root user (optional)
RUN useradd -m appuser || true
USER appuser

CMD ["python", "machine_server.py"]
