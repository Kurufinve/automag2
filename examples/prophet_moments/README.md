# prophet_moments

The same plan in three formats, one complete project per directory:

| directory | input file |
| --- | --- |
| `py/` | `input_automag.py` |
| `yaml/` | `input_automag.yaml` |
| `json/` | `input_automag.json` |

Run one of them, not this directory:

```bash
cd py          # or yaml, or json
./run_pipeline.sh --dry-run     # plan only
./run_pipeline.sh               # full run
```

Prophet predicts the magnetic moments first and then the energy of the predicted configuration (two model passes per calculation).
