FROM python:3.12-slim

WORKDIR /app
COPY pipeline ./pipeline
COPY tests ./tests
COPY web ./web

# Generate initial snapshot if not present
RUN test -f web/data/screener_snapshot.json || python3 -m pipeline.run_sync --mode demo

EXPOSE 8080
CMD ["python3", "-m", "http.server", "8080", "--directory", "web"]
