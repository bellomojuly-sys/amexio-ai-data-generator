# Production image: the generator page, the template studio and the monitoring
# dashboard on one server. Build: docker build -t amexio .   Run: docker run -p 8000:8000 amexio
#
# Set LLM_API_KEY on the host to run Claude (paid). The app has no login: anyone
# with the link can start paid runs (team decision 11 Dec: the link stays in the team).
# The databases live in /data: mount a persistent disk there to keep the run history.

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
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 DATABASE_URL=sqlite:////data
RUN mkdir -p /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY . .
COPY --from=export /src/generator/Second_demo_generator/site/v1_export.js generator/Second_demo_generator/site/
# Downloads the pinned Pyodide release from its CDN and checks every file's sha256.
RUN python -m generator.Second_demo_generator.build_bundle --pyodide
# SQLite needs one process: one worker, several threads. A Claude run of 25 employees
# takes minutes: the timeout leaves it 15.
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 900 wsgi:application"]
