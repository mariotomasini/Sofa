ARG BASE_IMAGE=docker.io/library/python:3.13-slim
FROM ${BASE_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3
WORKDIR /app
COPY requirements.txt .
RUN pip install --only-binary=:all: --no-cache-dir -r requirements.txt \
    && mkdir -p /modelli && chown 10001:10001 /modelli
COPY --chown=10001:10001 *.py *.html *.js ./
USER 10001:10001
CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
