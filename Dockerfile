FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt vosk==0.3.45 && useradd -u 10001 -m rg && mkdir -p /app/data && chown rg:rg /app/data
COPY --chown=rg:rg . .
RUN install -d -m 0750 -o rg -g rg /app/artifacts
USER rg
ENV RG_BIND=0.0.0.0 PORT=8250
EXPOSE 8250
CMD ["python", "server.py"]
