FROM python:3.12-slim-bookworm

# Free fonts with the same letter widths as Calibri, Cambria, Arial, Times and Verdana, so edited PDFs keep their look.
RUN apt-get update && apt-get install -y --no-install-recommends \
      fonts-crosextra-carlito fonts-crosextra-caladea fonts-liberation fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Keeps memory low enough for a 512 MB server.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py LICENSE ./
COPY tailor tailor
COPY web/dist web/dist

RUN useradd --system app
USER app
CMD ["python", "server.py"]
