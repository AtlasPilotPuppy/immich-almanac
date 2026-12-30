# One image for the page, the runner and the worker, which differ in their command only. It holds the code, the built pages and the files of deploy/, so
# nothing of this folder is needed where it runs. Settings, photos and what Almanac keeps are mounted, see compose.yml.
#   docker compose -f deploy/compose.yml build      or, from a commit and named after it:  deploy/image.sh
FROM docker.io/library/node:22-slim AS pages
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN NEXT_TELEMETRY_DISABLED=1 npm run build

FROM docker.io/library/python:3.12-slim
RUN pip install --no-cache-dir "httpx>=0.27" "numpy>=2" "pillow>=11" "psycopg[binary,pool]>=3.2" "starlette>=0.45" "uvicorn>=0.34" "jsonschema>=4.22" "numcodecs>=0.15" "holidays>=0.111" "cryptography>=43"
# One thread for each core costs more than it brings for sums this small
ENV OPENBLAS_NUM_THREADS=4 PYTHONPATH=/almanac/prototype PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ALMANAC_CONFIG=/almanac/local/almanac.toml
WORKDIR /almanac
COPY LICENSE NOTICE.md ./
COPY deploy/compose.yml deploy/with-immich.yml deploy/init-db.sh deploy/backup.sh deploy/
COPY contracts contracts
COPY prototype prototype
RUN python -m compileall -q prototype/almanac
COPY --from=pages /web/out web/out
USER 1000:1000
ENTRYPOINT ["python", "-m", "almanac"]
