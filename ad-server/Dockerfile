FROM python:3.11-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application
COPY ad2.py .
COPY server.py .

# Create outputs directory
RUN mkdir -p /app/outputs

EXPOSE 8000

CMD ["python", "server.py"]
