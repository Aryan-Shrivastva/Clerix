FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 CREWAI_DISABLE_TELEMETRY=true OTEL_SDK_DISABLED=true
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY clerix ./clerix
COPY policies ./policies
COPY static ./static
COPY db ./db
COPY tests ./tests
COPY scripts ./scripts
EXPOSE 8000
CMD ["uvicorn", "clerix.api:app", "--host", "0.0.0.0", "--port", "8000"]
