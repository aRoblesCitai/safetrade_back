FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY price_ingestor.py .
COPY symbol_utils.py .

# Run the ingestor
CMD ["python", "price_ingestor.py"]
