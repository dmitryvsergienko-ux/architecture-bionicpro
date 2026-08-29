FROM python:3.12-slim

WORKDIR /srv
RUN pip install --no-cache-dir clickhouse-connect==0.8.15
COPY seed.py .

CMD ["python", "seed.py"]
