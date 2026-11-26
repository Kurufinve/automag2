# prophet_mae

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

`4_mae` on Prophet energies.  The released model is isotropic, so the MAE comes out as ~0; the example shows how the stage is wired.
