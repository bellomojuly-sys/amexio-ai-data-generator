# Production image: the generator page, the template studio and the monitoring
# dashboard on one server. Build: docker build -t amexio .   Run: docker run -p 8000:8000 amexio
#
# Without LLM_API_KEY the server only runs the offline fake model (no cost).
# Do NOT set LLM_API_KEY on a public site: the app has no login, so anyone with
# the link could start paid runs.

# Stage 1: AMEXIO's exporter (v1) bundled for the browser.
FROM node:22-slim AS export
WORKDIR /src
COPY generator/demo_dossier_generator/package.json generator/demo_dossier_generator/package-lock.json generator/demo_dossier_generator/
RUN npm ci --prefix generator/demo_dossier_generator
COPY generator ./generator
RUN node generator/Second_demo_generator/build_v1_export.mjs

# Stage 2: the Python server, with the page's Python bundle and Pyodide.
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY . .
COPY --from=export /src/generator/Second_demo_generator/site/v1_export.js generator/Second_demo_generator/site/
# Downloads the pinned Pyodide release from its CDN and checks every file's sha256.
RUN python -m generator.Second_demo_generator.build_bundle --pyodide
# SQLite needs one process: one worker, several threads. Long Claude runs need the timeout.
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 300 wsgi:application"]
