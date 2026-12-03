# Export: one validated case → OpenText Object Importer package

**Owner:** Stylianos (A2, Integration & Export) · **Contract:** [`docs/EXPORT_CONTRACT.md`](../docs/EXPORT_CONTRACT.md) (v3)

Takes the export input of contract §1 (one dossier, built from a validated `Case` + `rules.db` by the BR-00a function) and writes `import.xml` plus the PDFs it points to. Standard library only.

```bash
python -m export.exporter export/sample_case.json out/     # out/import.xml + out/files/*.pdf
python -m pytest export                                     # 19 tests
```

In the pipeline (same Python service, BE-01):

```python
from export.exporter import export_case, ExportBlocked
xml_path, files = export_case(export_input, out_dir)        # export_input: dict, contract §1
```

| File | What |
|---|---|
| `exporter.py` | the module: PDF writer, `import.xml` builder, input check (§9 rule 9), package self-check (§9 rules 1–8) |
| `sample_case.json` | the §1 input for reference dossier 100101 (5 documents, ISO dates, type keys) |
| `test_exporter.py` | the package, the v3 changes (ISO → YYYYMMDD, type key + label, `DataType = SYNTHETIC`, numbered repeats), permissions, and 9 blocked inputs |

**What it does not do:** validate the case (the case model does, DB-01), decide permissions or titles (they arrive in the input, from `rules.db` and the templates), or produce `versioncontrol` / `update` steps (deferred, contract §8). A real OpenText test import is still owed by AMEXIO.
