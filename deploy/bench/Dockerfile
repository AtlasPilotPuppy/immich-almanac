FROM python:3.12-slim
RUN pip install --no-cache-dir "httpx>=0.27" "numpy>=2" "pillow>=11" "psycopg[binary]>=3.2" "jsonschema>=4.22" "numcodecs>=0.15" "holidays>=0.111" "cryptography>=43"
USER 1000
ENV PYTHONPATH=/almanac/prototype:/almanac/eval
WORKDIR /almanac/eval
CMD ["python", "-m", "almanac", "work"]
