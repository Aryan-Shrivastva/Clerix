FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 OTEL_SDK_DISABLED=true LANGSMITH_TRACING=false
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
