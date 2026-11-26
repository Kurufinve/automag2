# prophet_then_vasp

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

13 instances: Prophet locally and VASP on a cluster, for the original and for the VASP-relaxed cell.  The VASP half needs a real cluster (`hosts.cluster` in the input file).
