# AMEXIO AI Data Generator

The local web app brings PDF template preparation, dossier generation, AMEXIO
export and the monitoring dashboard together. It uses the Python pipeline and
case model for generation, SQLite for run history, and the original PDF and
`import.xml` exporter for the import package.

## Run locally

On Windows, double-click **Start AMEXIO.vbs** after setup. It starts the local
server when needed and opens the generator in your default browser.

From the repository root, with Python and Node.js/npm available:

```sh
python -m pip install -r requirements.txt
npm ci --prefix generator/demo_dossier_generator
node generator/Second_demo_generator/build_v1_export.mjs
python -m generator.Second_demo_generator.build_bundle --pyodide
python -m app
```

Open [the generator](http://127.0.0.1:5000/). Use **Monitoring** in the header to
open the dashboard. The initial browser asset build downloads the pinned
Pyodide runtime. Use `--port 5001` with `python -m app` if port 5000 is occupied.

1. In **PDF Template Studio**, upload example PDFs, review detected fields, and
   apply the proposed configuration. You can also configure a run directly.
2. Review **Configure** and preview the generation stages as needed. The default
   fake model works offline. To enable Claude, set `LLM_API_KEY` in the server
   environment before launch. The Claude API runs each requested preview
   independently and can incur charges.
3. Approve a full generation run. The server saves its run ID, cases and stage
   traces to the SQLite database read by Monitoring.
4. Download the run ZIP. A successful package check adds PDFs and `import.xml`
   to the ZIP. Keep the page open until you download it.

The Studio's template ZIP contains edited layouts. The dossier import package
uses the original exporter's built-in layouts. The dashboard tracks generation
and its resulting cases. The export is built and downloaded in the browser.

The database defaults to `database/data/`. Set `DATABASE_URL` to a
`sqlite:///...` directory to use a separate database. The app binds to
`127.0.0.1` for local use.

## Deploy on a website

The `Dockerfile` builds everything the page needs (AMEXIO's exporter with
Node, the Python bundle, the pinned Pyodide release) and serves the app with
gunicorn on the port in `PORT` (default 8000). Any host that builds a
Dockerfile works (for example Render or Hugging Face Spaces):

```sh
docker build -t amexio .
docker run -p 8000:8000 amexio
```

- **Claude:** set `LLM_API_KEY` (an Anthropic key) in the host's environment
  settings, never in git. `AMEXIO_LLM_MODEL` changes the model (default in
  `pipeline/llm.py`). The app has no login: anyone with the link can start
  paid runs, so share the link only inside the team. The template studio's
  field detection uses the Portkey key each user types in the page.
- **Run history:** the image keeps both databases in `/data`
  (`DATABASE_URL=sqlite:////data`). `render.yaml` deploys on Render's free
  plan, which has no persistent disk: the history is lost whenever the service
  restarts, redeploys or sleeps (after 15 minutes without visits). To keep it,
  use a paid plan and mount a disk at `/data`.
- One gunicorn worker with threads: SQLite takes one writer at a time.
