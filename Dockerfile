FROM python:3.11-slim

# Install FFmpeg
RUN apt-get update && apt-get install -y \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy app
COPY . .

# Create folders
RUN mkdir -p uploads processed

# Expose port
EXPOSE 10000

# Run with gunicorn
CMD gunicorn --worker-class eventlet -w 1 --bind 0.0.0.0:$PORT app:app --timeout 300