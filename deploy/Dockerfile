# The page, the runner and the worker are one image with different commands. Code, pages and open data are mounted, see compose.yml.
FROM python:3.12-slim
RUN pip install --no-cache-dir "httpx>=0.27" "numpy>=2" "pillow>=11" "psycopg[binary,pool]>=3.2" "starlette>=0.45" "uvicorn>=0.34" "jsonschema>=4.22" "numcodecs>=0.15" "holidays>=0.111" "cryptography>=43"
USER 1000
# One thread for each core costs more than it brings for sums this small
ENV OPENBLAS_NUM_THREADS=4 PYTHONPATH=/almanac/prototype PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ALMANAC_CONFIG=/almanac/local/almanac.toml
WORKDIR /almanac
ENTRYPOINT ["python", "-m", "almanac"]
