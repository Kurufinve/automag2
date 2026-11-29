# Automag 2

An automatic workflow for magnetic materials: it finds the ground collinear
magnetic state of a structure, computes the Heisenberg exchange couplings and
estimates the critical temperature of the magnetically ordered → paramagnetic
transition, and evaluates the magnetocrystalline anisotropy energy (MAE).

Everything is driven from **one input file and one command**.  Automag 2 decides
what has to run next, starts the calculations itself (in-process, as separate
processes, or through a batch scheduler on this or another machine), stores the
progress in SQLite, and can be stopped and resumed at any point.

> **Automag 2** continues [Kurufinve/automag](https://github.com/Kurufinve/automag),
> the fork of the original [michelegalasso/automag](https://github.com/michelegalasso/automag)
> in which the MAE stage and the current stage scripts were written.  The fork
> stays as the parent of this work; development continues in
> [Kurufinve/automag2](https://github.com/Kurufinve/automag2).  See
> [Which repository is which](#which-repository-is-which).
> The *names inside the code* keep the old prefix on purpose: `run_automag.py`,
> `input_automag.py`, `automag_state.sqlite`, the `AUTOMAG_*` environment
> variables, the `automag` conda environment and the `dist/run_automag` bundle.
> Only the project name changed, so existing scripts and projects keep working.

```
structure ──► conv_tests ──► coll ──► relax ──► monte_carlo ──► Tc
                   │           │                      ▲
                   └─ lin_response (U)                │
                               └──────────────────► mae ──► MAE, K1, K2
```

| stage | directory | what it does |
| --- | --- | --- |
| `conv_tests` | `0_conv_tests` | ENCUT / k-mesh / SIGMA convergence tests |
| `lin_response` | `1_lin_response` | Hubbard U by linear response |
| `coll` | `2_coll` | enumeration and single-point energies of collinear magnetic configurations |
| `relax` | `2_relax` | re-relaxation of the most stable configuration |
| `monte_carlo` | `3_monte_carlo` | exchange couplings (Heisenberg model) + VAMPIRE/ESpinS run |
| `mae` | `4_mae` | magnetocrystalline anisotropy: θ/φ scan, easy/hard axis, K1, K2 |

## What this version can do

* **One controlling file** (`input_automag.py|yaml|json`) for every stage, with
  per-instance overrides and several calculators in one run.
* **Three ways to run it**: supervised (`--wait`/`--daemon`), one-shot
  (`--once`, cron-friendly) and step-by-step (`--steps`, the historical
  behaviour).
* **Resumable**: the state of every step and every started job lives in
  `automag_state.sqlite`; an interrupted run continues where it stopped, and a
  changed setting re-runs only the steps it affects.
* **Anywhere**: a step can run in the automag process, as a separate local
  process, as a local batch job (SLURM/PBS), or on a remote machine (also via
  its scheduler).  The choice is per step in the input file.
* **Parallel**: the independent calculations of a step are started as separate
  jobs with a configurable limit; `4_mae` respects the `z → θ/φ → curve` order
  on its own.
* **Convergence studies**: give a parameter of `4_mae` as a list
  (`"encut": [400, 500, 600]`) and every combination becomes an independent MAE
  calculation, compared in a convergence summary.
* **Calculator-agnostic**: VASP (reference), Quantum ESPRESSO, FHI-aims, ASE
  calculators and custom plugins; a stage may read the `2_coll` results of a
  *different* calculator.
* **Works out of the box**: the Prophet-V1-Mag checkpoints ship in `models/`,
  so a directory with nothing but a structure file gets a working DFT-free plan
  (`2_coll` with the neural-network model) without any input file.
* **Self-contained binary**: the compiled build carries Python, the stage
  scripts, `prophet_spin` and (optionally) the model checkpoints, and runs on a
  machine without conda — 5.7 GB with CUDA torch, 834 MB with CPU torch,
  359 MB without torch at all.

Installation and the optional single-file build: **[docs/INSTALL.md](docs/INSTALL.md)**.
Developer/agent reference: **[docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md)**.

## Which repository is which

Three repositories carry the name "automag"; they are generations of one line,
not three independent programs.

| | [michelegalasso/automag](https://github.com/michelegalasso/automag) — upstream original | [Kurufinve/automag](https://github.com/Kurufinve/automag) — fork, the direct parent | [Kurufinve/automag2](https://github.com/Kurufinve/automag2) — this repository |
| --- | --- | --- | --- |
| what it is | the published software (GPL-3.0), last commit 2023-02-06 | a fork of it that kept being developed: the MAE stage and the current stage scripts were written here (last commit on `master` 2026-10-30) | the continuation of the fork's development branch, published as its own project |
| stages | `0_conv_tests`, `1_lin_response`, `2_coll`, `3_monte_carlo` | the same four **+ `4_mae`** | the same five **+ `2_relax`**; `4_mae` gained parameter sweeps |
| tracked files | 28 | 64 | 261 |
| configuration | one hand-edited `input.py` per stage | `input_template.py` per stage plus example project directories | one `input_automag.{py,yaml,json}` for the whole run, per-instance overrides |
| how work is driven | FireWorks + MongoDB, `qlaunch -r rapidfire` | the same | built-in scheduler (`pipeline/`), SQLite state, `--wait`/`--daemon`/`--once`/`--status`; FireWorks still selectable |
| calculators | VASP only | VASP for the DFT stages, an ESpinS writer next to VAMPIRE | registry: VASP, Quantum ESPRESSO, FHI-aims, Prophet, any ASE calculator |
| resuming an interrupted run | by hand | by hand | automatic, per step and per calculation |
| tests, docs, examples, binaries | none | `AGENTS.md` | `tools/*test*` (no DFT needed), `docs/`, 19 example projects, self-contained builds |
| status | untouched since 2023 | kept as the parent; its `deepseek_1017_refactoring` branch is an ancestor of `automag2/master` | active |

An existing project keeps working: the stage directories, the `CalcFold` result
names and the per-stage `input.py` files are the same in all three, so results
written by any of them are readable by the others.

## What Automag 2 changes

Compared with the fork it grew out of:

| | fork `Kurufinve/automag` (64 files) | Automag 2 (261 files) |
| --- | --- | --- |
| stages | the four stages + `4_mae` | **+ `2_relax`** (re-relaxation of the ground state); `4_mae` gained a θ/φ scan summary, easy/hard axis, K1/K2 and convergence sweeps |
| configuration | `input_template.py` per stage, copied into example project directories | **one `input_automag.{py,yaml,json}`** for the whole run, per-instance overrides, several calculators in one pipeline |
| orchestration | FireWorks + MongoDB: `1_submit.py`, then `qlaunch -r rapidfire`, then `2_plot_results.py` | **built-in scheduler** (`pipeline/`): state in `automag_state.sqlite`, `--wait` / `--daemon` / `--once` / `--status` / `--report`; FireWorks still available (`use_fireworks`) |
| resuming | re-run the same `*_submit.py` by hand | every step and every started job is recorded: an interrupted run continues where it stopped, and a changed setting re-runs **only the affected steps** |
| where a job runs | wherever `qlaunch` submits it | per step: **in this process, as a separate process, as a local SLURM/PBS job, or on a remote machine** over ssh (also through its scheduler) |
| parallelism | `qlaunch -m N` over the FireWorks queue | `max_parallel` per stage; dependencies respected (`z → θ/φ → MAE_curve` in `4_mae`, `coll → monte_carlo` elsewhere) |
| calculators | VASP only (`ase/run_vasp.py`, `VASP_SCRIPT`); an ESpinS writer next to VAMPIRE | registry in `calculators/`: **VASP, Quantum ESPRESSO, FHI-aims, Prophet (`prophet_spin`), any ASE calculator**; a stage may read the `2_coll` results of a different calculator |
| DFT-free runs | — | **Prophet-V1-Mag checkpoints** in `models/`; a directory with nothing but a structure file gets a working plan |
| convergence | ENCUT / k-mesh / SIGMA tests | the same, plus a **parameter sweep in `4_mae`** (`"encut": [400, 500, 600]`) with a convergence summary |
| deployment | clone + venv + FireWorks + enumlib + VAMPIRE on `PATH` | the same, **or a self-contained binary** (5.7 GB with CUDA torch, 834 MB CPU, 359 MB without torch) |
| tests and docs | `AGENTS.md` and the stage templates only | `tools/*test*` pass without DFT or a cluster; `docs/AGENT_GUIDE.md`, `docs/INSTALL.md`, **19 example projects** (13 directories; three keep `py/`, `yaml/`, `json/` variants) |

What did **not** change across all three repositories: the stage directory names,
the `CalcFold` result names and formats, the per-stage `input.py` files (still
read), the `AUTOMAG_*` environment variables, and the VASP / enumlib / VAMPIRE
data flow.  An existing project keeps its results, and `run_automag.py --dry-run`
shows what Automag 2 would do with it before anything is executed.

## Installation

Python **3.10+** is required (3.12 is tested).  Pick one of the three ways; all
three are described in detail in [docs/INSTALL.md](docs/INSTALL.md).

### 1. conda (recommended)

```bash
conda create -n automag python=3.12 -y
conda activate automag
git clone https://github.com/Kurufinve/automag2.git && cd automag2

# DFT calculators, stage scripts, pipeline
python -m pip install -r requirements.txt

# optional: the Prophet calculator (torch, ~2 GB download)
python -m pip install -r requirements-prophet.txt
```

Windows (64-bit Python 3.12): the same two files have Windows counterparts that
pin packages with `win_amd64` wheels and skip the POSIX-only `gunicorn`; the
prophet file installs the CPU torch wheel of the version the checkpoints were
exported with:

```bat
python -m pip install -r requirements-windows.txt
python -m pip install -r requirements-prophet-windows.txt      :: optional
```

### 2. venv without conda

```bash
python3 -m venv ~/venvs/automag && source ~/venvs/automag/bin/activate
cd automag2
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-prophet.txt      # optional
```

### 3. System Python (no conda, no venv)

```bash
# RHEL/Rocky: sudo dnf install python3.12 python3.12-devel gcc gcc-c++ #                          blas-devel lapack-devel
# Debian/Ubuntu: sudo apt install python3 python3-venv python3-dev g++ #                          libblas-dev liblapack-dev
cd automag2
python3 -m pip install --user -r requirements.txt
python3 -m pip install --user -r requirements-prophet.txt   # optional
```

`enumlib` (the magnetic-configuration enumerator used by `2_coll`) and the
Monte Carlo backends are external programs, not Python packages:

```bash
./build.sh --external            # download + compile enumlib / VAMPIRE / ESpinS
./build.sh --external --espins-path /path/to/mc.x   # or register existing ones
```

Without them `2_coll` stops with a clear message; see
[INSTALL §6](docs/INSTALL.md).

### Check the installation

```bash
python -m py_compile run_automag.py                # all sources parse
python tools/smoke_test.py                        # fast, no DFT code needed
cd examples/vasp && python ../../run_automag.py --dry-run --wait
```

## Run from source

```bash
source /path/to/miniconda3/bin/activate automag     # or: source ~/venvs/automag/bin/activate
cd my_project                                       # input_automag.py + structure.vasp
python /path/to/automag/run_automag.py --dry-run --wait   # show the plan, run nothing
python /path/to/automag/run_automag.py --wait             # run everything and wait
```

Results are written next to `input_automag.py`: the stage directories
(`0_conv/`, `2_coll/`, `2_relax/`, `3_monte_carlo/`, `4_mae/`),
`CalcFold/`, `geometries/` and `automag_state.sqlite`.  The automag checkout is
never written to.

Without `--wait` (or `--once` / `--daemon`) the command runs **one pass of the
whole stage** - `1_submit.py` *and* the analysis (`2_plot_results.py`) - and
stops.  It keeps **no state**: `automag_state.sqlite` is written only by
`--wait`, `--once` and `--daemon`, which are the modes that resume a pipeline
and remember which jobs were already started.  A bare run therefore neither
waits for externally submitted DFT jobs nor can be resumed - use
`--wait` (one command, waits for everything) or `--once` (one pass, records
what it started, run it again to continue); the launchers in `examples/*/`
do exactly that.  To redo only the analysis of a finished run:
`run_automag input_automag.py --steps postprocess`.

### No input file at all

```bash
mkdir Fe4O6 && cd Fe4O6
cp /somewhere/structure.vasp .
python /path/to/automag/run_automag.py --wait
```

If the directory holds nothing but a structure (`structure.vasp`, `POSCAR`,
`*.vasp`, `*.cif`, `*.poscar`), automag writes a default `input_automag.py` and
continues with it - no DFT code, no cluster, no input file:

* `2_coll` enumerates the magnetic configurations and evaluates them with the
  bundled Prophet-V1-Mag model, **predicting the magnetic moments first**
  (`"predict_moments": True`: the moment head gives the moments of every atom,
  then the energy model is evaluated for them);
* `3_monte_carlo` fits the Heisenberg couplings with whichever backend is
  registered in `external/codes.json` - VAMPIRE or ESpinS (`vampire` is
  preferred); if neither is available the stage is left out with a warning and
  `./build.sh --external` installs them.

The generated file is an ordinary input file; edit it to change anything.  A
`2_coll` of this size takes a few minutes per configuration on CPU, and the
couplings of a 10-atom cell come from few independent configurations - raise
`supercell_size` for a real fit.  `4_mae` is **not** part of the default plan:
the released Prophet weights are isotropic, so the anisotropy would be zero
(see `examples/prophet_mae/` if you need the stage).

### Run modes

| command | behaviour |
| --- | --- |
| `--wait` | run the whole pipeline, waiting for the calculations between steps |
| `--daemon` | same, but keep running and supervise |
| `--once` | advance until a step must wait, record it, exit (cron-friendly) |
| `--status` / `--report` | print the stored state / a summary and exit |
| `--dry-run` | print the plan, execute nothing |
| `--steps submit,postprocess`, `--stages coll,mae`, `--instances coll_vasp` | restrict what runs |
| `--execution process`, `--fresh`, `--state-file P`, `--poll-interval S` | override execution/state settings |
| `--list-stages`, `--list-hosts` | what the pipeline knows about |

`--wait`/`--once` resume from `automag_state.sqlite`: an interrupted run
continues where it stopped, and a changed setting re-runs only the steps it
affects.

### Launchers shipped with every example

`examples/*/` contain ready-made scripts: copy the directory anywhere, edit
`input_automag.py`, and run one of

```bash
./run_pipeline.sh                  # sources, one command, waits until finished
./run_pipeline_once.sh             # sources, one pass (manual restarts, cron)
./run_pipeline_once_loop.sh        # the same passes in a loop
./run_pipeline_compiled.sh         # compiled binary (AUTOMAG_EXE)
./run_pipeline_slurm.sh            # sources, the supervisor itself as a SLURM job
./run_pipeline_slurm_compiled.sh   # compiled binary, submitted to SLURM
```

See [examples/README.md](examples/README.md) for the environment variables
(`AUTOMAG_HOME`, `AUTOMAG_EXE`, `AUTOMAG_CONDA_ENV`, ...).

## The controlling file

`input_automag.py` in the launch directory (or `input_automag.yaml` /
`input_automag.json` — the order is `.py` → `.yaml`/`.yml` → `.json`; the same
fallback applies to the per-stage `input.*` files).  Minimal example:

```python
VASP_PARAMS = {
    "xc": "PBE", "prec": "Accurate", "ncore": 4, "encut": 600,
    "ediff": 1e-6, "ismear": 1, "sigma": 0.1, "nelm": 200, "kpts": 20,
    "lcharg": False, "lwave": False, "isym": 0,
    "ldau": True, "ldautype": 2, "ldaul": [2, -1],
    "ldauu": [4.0, 0], "ldauj": [0, 0], "ldauprint": 2,
}

PIPELINE = {
    "structure": "structure.vasp",
    "run": ["conv_tests", "coll", "relax", "monte_carlo", "mae"],

    "submit": {
        "calculator": "vasp",
        "use_fireworks": False,
        "jobheader": """#!/bin/bash
#SBATCH --nodes=1
#SBATCH --ntasks=16
#SBATCH --time=1-00:00:00
#SBATCH --partition=YOUR_PARTITION
""",
        "calculator_command": "mpirun vasp_std",
        "environment_activate": "source /path/to/conda.sh && conda activate automag",
    },

    "coll": {"supercell_size": 1, "spin_values": {"Fe": [4]}, "params": VASP_PARAMS},
    "relax": {"params": VASP_PARAMS, "relax_params": {"ibrion": 2, "isif": 3, "nsw": 100}},
    "monte_carlo": {"configuration": "lowest", "cutoff_radius": 4.1},
    "mae": {"configuration": "lowest", "Nph": 8, "Nth": 4, "N_MAE": 8,
            "params": VASP_PARAMS},
}
```

A fully commented version, including `conv_tests`, is
`examples/vasp/input_automag.py`; `examples/README.md` lists the ready-made
setups.

### Top-level keys

| key | meaning |
| --- | --- |
| `structure` | **required**; absolute, relative to the input file, or a name in `automag/geometries` |
| `workdir` | where results are written (default: the launch directory) |
| `struct_suffix` | suffix added to the `CalcFold` compound directory |
| `run` | stages to execute, in order — names or instance dictionaries |
| `submit`, `common` | settings shared by every stage (calculator, job header, environment, `use_fireworks`, `auto_submit`, `parallel_over_configurations`, `external_codes`) |
| `hosts` | named execution hosts (see [Where a step runs](#where-a-step-runs)) |
| `execution` | default execution plan: mode, `max_parallel`, `max_attempts`, per-phase overrides |
| `max_parallel_tasks`, `max_attempts`, `poll_interval` | short forms of the above |
| `state_file` | SQLite file (default `<workdir>/automag_state.sqlite`) |
| `wait_timeout`, `wait_interval`, `wait_stable_seconds` | bounds of the supervision loop (default 30 days / 60 s / 600 s) |
| `wait_for_monte_carlo_output` | keep waiting for an external `3_monte_carlo/output` |
| `calculators`, `calculator_plugins` | per-calculator settings and extra interface modules |
| `<stage>` | settings of one stage (`"coll": {...}`), see [Stages](#stages-and-phases) |

### Stage instances

`run` may mix the same stage several times with different calculators:

```python
"run": [
    {"id": "coll_qe", "stage": "coll", "calculator": "espresso",
     "params": QE_PARAMS},
    {"id": "coll_vasp", "stage": "coll", "calculator": "vasp",
     "params": VASP_PARAMS},
    {"id": "relax_vasp", "stage": "relax", "calculator": "vasp",
     "coll_calculator": "espresso", "on_missing": "skip"},
    {"id": "mae_vasp", "stage": "mae", "calculator": "vasp",
     "coll_calculator": "vasp", "host": "cluster1", "max_parallel": 8},
],
```

| instance key | meaning |
| --- | --- |
| `id` | name of the instance (`--instances` selects it); unique |
| `stage`, `calculator` | **required** |
| `coll_calculator` / `coll_instance` | whose `2_coll` results this instance reads |
| `depends_on` | explicit instance dependencies |
| `on_missing`, `on_unsupported` | `error` (default) or `skip` when prerequisite results / stage support are missing |
| `reuse` | skip the instance when its output already exists |
| `host` | host name (or an inline host dictionary) for all steps of the instance |
| `execution`, `max_parallel`, `max_attempts`, `header` | per-instance execution plan |
| `steps` | phases of this instance, overriding the defaults |
| `work_dir` | explicit working directory of the instance |

Without the `id`/`stage` form, `run: ["coll", "mae"]` creates one instance per
stage, named after it.

## Running

| command | behaviour |
| --- | --- |
| `run_automag.py` | run the selected phases **once**, in order (default: `submit`) |
| `run_automag.py --wait` | run everything, polling the started jobs between steps; resumable |
| `run_automag.py --daemon` | same supervision loop, meant for a long-running process (nohup/systemd) |
| `run_automag.py --once` | advance until a step must wait for external programs, record the state, exit |
| `run_automag.py --status` | print the stored state |
| `run_automag.py --report` | detailed report: steps, hosts, running jobs and their ids |
| `run_automag.py --list-stages` | stages and phases |
| `run_automag.py --list-hosts` | the resolved hosts |
| `run_automag.py --dry-run` | build the plan and the stage inputs, execute nothing |

Selection and overrides: `--steps submit,postprocess`, `--stages coll,relax`,
`--instances coll_vasp,mae_vasp`, `--execution auto|inprocess|process|scheduler`,
`--state-file PATH`, `--poll-interval SECONDS`, `--wait-timeout SECONDS`,
`--fresh` (forget the stored state and start over).

### Supervised run (`--wait` / `--daemon`)

```
step 1  ──► launch its jobs ──► poll until they finish ──► verify results
                                  │
step 2  ◄─────────────────────────┘   (only when its dependencies are done)
```

Every step is a stage script (`1_submit.py`, `2_plot_results.py`, ...) started
by automag; its *calculations* are the individual VASP jobs.  The runner

1. starts a step when its dependencies are satisfied,
2. lets the step register the calculations it wants (a manifest in the stage
   directory) and starts them — up to `max_parallel` at a time,
3. polls their state (process id, or `squeue`/`qstat`), records every change in
   SQLite,
4. when all of them have results, continues with the next step.

With `--once` the same thing happens for exactly one pass: it starts what can
be started, records the job ids and exits; run the same command again later to
continue.  That makes it suitable for cron:

```cron
*/20 * * * * cd /work/project && /path/to/run_automag.py --once >> automag.log 2>&1
```

### State and resuming

The state file (`automag_state.sqlite`, `--state-file` to move it) holds one row
per **step** (`mae_vasp.submit`) and per **job**:

```
step      status, host, started_at, finished_at, config_hash, reset_at, detail
job       task_key, step, host, kind (process|slurm|pbs), external_id,
          launcher, workdir, command, items, attempts, status, detail
```

`--status` prints the summary, `--report` adds the running jobs and their
scheduler ids.  The database can be inspected with any SQLite client; it is the
only place where automag keeps its own bookkeeping.

Resuming is automatic: a step whose results exist is `done` and is skipped, a
job that is still alive is adopted instead of being started twice, a job that
disappeared without producing results is retried (`max_attempts`, default 3).

### Changing the settings in the middle of a run

Every step stores a hash of the settings it was started with.  Rerunning the
pipeline after editing `input_automag.py` compares the hashes:

* unchanged steps keep their status and are **not** recomputed;
* a step whose settings changed is reset: its recorded jobs and results are
  dropped, the affected calculations start again (a stale result on disk is not
  reused);
* a changed parameter that also changes the directory name (e.g. another
  `encut`) resets the step too, but only the calculations of the new parameter
  set are started — the old directories stay on disk and their results are not
  reused.

`--fresh` ignores the whole stored state and rebuilds the pipeline from
scratch.

## Where a step runs

Each stage instance picks a **host**; the host describes the machine and how
commands reach it:

```python
PIPELINE = {
    "hosts": {
        "local":   {"transport": "local"},
        "cluster": {"transport": "ssh",
                    "host": "login.cluster.example", "user": "me",
                    "identity_file": "~/.ssh/id_ed25519",
                    "automag_home": "/shared/automag",   # checkout on that machine
                    "python": "python3",
                    "scheduler": "slurm"},               # slurm | pbs | none
        "container": {"transport": "shell",              # commands through a wrapper
                      "wrapper": "docker exec -i automag"},
    },
    "run": [
        {"id": "coll",  "stage": "coll", "calculator": "vasp", "host": "cluster"},
        {"id": "mae",   "stage": "mae",  "calculator": "vasp", "host": "local"},
        {"id": "relax", "stage": "relax", "calculator": "vasp",
         "host": {"transport": "ssh", "host": "gpu.example", "user": "me",
                  "automag_home": "/opt/automag", "scheduler": "pbs"}},
    ],
}
```

| transport | how a command is executed |
| --- | --- |
| `local` (default) | `subprocess` on this machine |
| `ssh` | the same command prefixed with `ssh` (`BatchMode=yes`; keys must work) |
| `shell` | through `wrapper` on this machine, e.g. inside a container |

`workdir`, `automag_home`/`automag_exe`, `python`, `environment` (`module load`,
`source ...`), `ssh_options`, `port` are all optional; `--list-hosts` prints the
resolved table, and the resolved host of every step is recorded in the state
file.

### How a step is executed (smart default)

The *stage script* and its *calculations* are two different things:

* the stage script (`2_plot_results.py`, ...) runs either **in the automag
  process** (`inprocess`) or as a **separate process** (`process`).  `auto`
  (default) picks `process`, and falls back to `inprocess` on a machine that
  cannot afford another process.  A step on a remote host always runs as a
  separate process there.  `execution: "scheduler"` makes the script itself a
  batch job — never chosen automatically;
* the calculations are started with `sbatch`, `qsub` or as plain processes.
  `auto` (default) looks at the job header of the step: `#SBATCH` directives →
  SLURM, `#PBS` → PBS/Torque, otherwise a local process.  A host with
  `"scheduler": "slurm"|"pbs"` selects the scheduler for all its steps.

That is the "smart" behaviour the input file relies on: a header with batch
directives means batch jobs, no directives mean plain processes, and the host
decides *where*.

### Parallelism

Every calculation of a step is an independent job, so the calculations of a
step run in parallel up to the limit:

```python
"execution": {"max_parallel": 8},          # default for every step
"coll": {"max_parallel": 16},              # per stage
{"id": "mae_vasp", ..., "max_parallel": 4} # per instance
{"id": "mae_vasp", ..., "execution": {"mode": "process",
                                      "phases": {"submit": {"max_parallel": 2}}}}
```

Dependencies between calculations are respected automatically.  In `4_mae` the
reference calculation `z` finishes before the θ/φ scan starts, and the scan
finishes before the `MAE_curve` rotations — no manual ordering is needed.  A
calculation that dies without producing a result is retried (`max_attempts`,
default 3); after that the step continues with the results that do exist and
prints how many are missing, which is what you want when a single magnetic
configuration refuses to converge.  If the missing results are needed, the
analysis step fails with the list of failures and the path to its log.

Logs of the steps are in `<stage dir>/.automag_logs/`.

## Stages and phases

| stage | directory | phases |
| --- | --- | --- |
| `conv_tests` | `0_conv_tests` | `submit`, `postprocess` |
| `lin_response` | `1_lin_response` | `submit`, `postprocess` |
| `coll` | `2_coll` | `submit`, `postprocess` |
| `relax` | `2_relax` | `submit`, `postprocess` |
| `monte_carlo` | `3_monte_carlo` | `submit`, `run`, `espins`, `postprocess` |
| `mae` | `4_mae` | `submit`, `postprocess`, `axes`, `curve`, `curve_postprocess` |

`--wait` runs the phases in the right order, `2_coll` post-processing included,
so the dependent stages see the most stable configuration.  With `--steps` you
can run any subset by hand.

### `conv_tests`

Convergence of `ENCUT`, and of `SIGMA` + k-mesh:

```python
"conv_tests": {"mode": "kgrid",            # or "encut"
               "params": {...},
               "encut_values": range(500, 700, 50),
               "sigma_values": [0.05, 0.10],
               "kpts_values": range(10, 40, 10),
               "magnetic_atoms": ["Fe"],
               "configuration": "fm"}
```

`mode="encut"` sweeps `ENCUT`, `mode="kgrid"` sweeps `SIGMA` and `kpts`.
Defaults: ENCUT 500–1000 eV step 10, SIGMA 0.05–0.20 eV step 0.05, kpts 20–100
Å⁻¹ step 10.  `postprocess` plots energy vs parameter and prints the values
converged to 1 meV/atom w.r.t. the most accurate result.

### `lin_response`

Hubbard U by linear response.  Needs the dummy-atom POTCAR trick: the POTCAR of
the perturbed species is placed in the directory of `dummy_atom` of your
pseudopotential library.

```python
"lin_response": {"dummy_atom": "Zn", "dummy_position": 0,
                 "perturbations": [-0.1, -0.05, 0.0, 0.05, 0.1],
                 "params": {...}, "magnetic_atoms": ["Fe"]}
```

Produces `CalcFold/charges.txt` and the U plot; `U = 1/X - 1/X0`.

### `coll`

```python
"coll": {"supercell_size": 1,
         "spin_values": {"Fe": [4]},        # optional: HS, or [HS, LS]
         "magnetic_atoms": ["Fe"],          # optional: defaults to transition metals
         "lower_cutoff": 0,                 # optional: discard quenched moments
         "enumeration_mode": "enumlib",     # or "pymatgen"
         "params": {...}}
```

`enumlib` (default) uses the Wyckoff analysis driver; `pymatgen` uses
`MagneticStructureEnumerator` with `enumeration_strategies`
(`ferromagnetic`, `antiferromagnetic`, `antiferromagnetic_by_motif`,
`ferrimagnetic_by_motif`, `ferrimagnetic_by_species`, `nonmagnetic`) and an
optional `max_orderings`.  Both write the same `2_coll/trials_*/` layout
(`settingNNN.vasp` + `configurationsNNN.txt`), so later stages work with either.
`spin_values` and `magnetic_atoms` may be omitted — pymatgen's
`DEFAULT_MAGMOMS` are used.

`postprocess` writes the energy histogram, the table of configurations and
`..._most_stable_configuration.txt`, which the dependent stages read.

`supercell_size > 1` makes `2_coll` enumerate the supercell (the split settings)
in addition to the input cell, and the result table is written per calculated
cell (`CalcFold/Fe4O6_singlepoint_<calc>.txt` *and* `Fe8O12_singlepoint_<calc>.txt`).
`postprocess` reads every such table, compares the configurations as
**energy per atom** and writes `..._configurations_stability_ascending.txt` in
relative meV/atom with the minimum at 0.  The `..._statesNNN.txt` /
`..._energiesNNN.txt` pair that `monte_carlo` consumes always comes from the
single winning setting, i.e. from one cell, so the coupling fit stays
well defined; the winner's geometry is copied from
`trials_*/settingNNN.vasp`.

### `relax`

Re-relaxes the most stable configuration (`configuration: "lowest"`, or a
specific name), using the converged moments from `2_coll`:

```python
"relax": {"configuration": "lowest",
          "relax_params": {"ibrion": 2, "isif": 3, "nsw": 100, "ediffg": -0.01},
          "update_structure": False,      # True: copy the result into geometries/
          "params": {...}}
```

Result: `2_relax/relaxed_<state>.vasp` (and `.json`).

### `monte_carlo`

```python
"monte_carlo": {"configuration": "lowest",
                "cutoff_radius": 4.1,
                "control_group_size": 0.4,
                "append_coupling_constants": True,
                "magnetic_atoms": ["Fe"],
                "mc_backend": "vampire",          # or "espins"
                "temperature_start": 0,           # K (None = backend default)
                "temperature_end": 1200,          # K
                "temperature_step": 1,            # K between points
                # "temperature_points": 20,       # explicit count for ESpinS
                "mc_timeout": None}               # seconds
```

`submit` computes the exchange couplings (with the PCC of the Heisenberg model
as a quality measure) and writes the VAMPIRE unit cell / ESpinS inputs - the
material file `vamp.mat` carries the **converged** magnetic moments of the
chosen `2_coll` configuration, not the requested spin value;
`run` executes the Monte Carlo code (`vampire_run_command`,
`espins_run_command`, `vampire_input_file`, `vampire_material_file`,
`espins_output_file`, `espins_output_converter`, `vampire_dir`, `espins_dir`,
...); `postprocess` fits the magnetization curve and prints Tc and the critical
exponent.

The temperature scan is set the same way for both backends:

| key | VAMPIRE | ESpinS |
| --- | --- | --- |
| `temperature_start` | `sim:minimum-temperature` | `tem_start` |
| `temperature_end` | `sim:maximum-temperature` | `tem_end` |
| `temperature_step` | `sim:temperature-increment` | `tems_num = (end-start)/step + 1` |
| `temperature_points` | - | `tems_num` (overrides the step) |

Unset keys keep the backend's own default (VAMPIRE's bundled input scans
0-1200 K in 1 K steps).  VAMPIRE's input is patched in the copy under
`vampire/input` at run time; ESpinS's `<seedname>.mcin` is patched after the
`-inp2` step and created from `inp2.mcin` when ESpinS did not write one.  `wait_for_monte_carlo_output` keeps the old behaviour when you run
VAMPIRE by hand.

### `mae`

```python
"mae": {"configuration": "lowest",
        "Nph": 8, "Nth": 4, "N_MAE": 8,      # θ/φ scan and rotation curve
        "standardize_cell": True,
        "use_primitive_cell": True,
        "spin_values": {"Fe": [4]},
        "params": {...}}
```

Phases: `submit` (reference `z` + θ/φ scan), `axes` (easy/hard axis from the
scan), `curve` (rotations around the easy axis), `curve_postprocess` (K1, K2,
M0, (BH)max).  Output: `MAE_theta_phi_<conf>_U…_J…_K…_EN….txt`,
`MAE_curve_…txt`, plots and `.npy` arrays in `4_mae/outputs_<conf>/`.

#### Convergence study over the calculation parameters

Any sweepable parameter may be given as a **list** instead of a single value:

```python
"mae": {"Nph": 4, "Nth": 2, "N_MAE": 4,
        "params": {"encut": [400, 500, 600],   # 3 sets
                   "kpts": [10, 20],           # ×2 → 6 MAE calculations
                   "sigma": 0.1,               # fixed
                   "ldauu": [4.0, 0],          # NOT a sweep (per species)
                   ...}}
```

Sweepable keys: `encut`, `kpts`, `sigma`, `ediff`, `ediffg`, `prec`, `nelm`,
`ncore`, `lreal`, `ismear`, `kgamma`, `kspacing`, `lasph`, `amix`, `bmix`,
`nsw`, `ibrion`, `isif`.  Per-species lists (`ldauu`, `ldauj`, `ldaul`,
`setups`, `saxis`, `magmom`, ...) and an explicit `kpts` mesh (`[a, b, c]`) keep
their meaning.

Every combination becomes an independent MAE calculation in its own directory
(`..._K20_EN400_S01`, `..._K10_EN500_S02`, ...) with its own reference `z`, and
they are scheduled in parallel like any other calculations.  The analysis
writes one table per set plus

```
4_mae/MAE_convergence_<conf>.txt        MAE per set + relative change
4_mae/MAE_curve_convergence_<conf>.txt  MAE and K1 per set + relative change
```

```
set   parameters  MAE (MJ/m^3, per cell)
----  ----------  ----------------------
_S01  encut=400   47.736179
_S02  encut=500   47.736179

relative change of MAE (MJ/m^3, per cell) between successive sets:
  encut=400 -> encut=500: 0.00 %
```

`sweep_sets.json` in the stage directory records which sets belong to the
current run, so results of an earlier parameter set are never mixed in.

## Calculators and interfaces

The pipeline never branches on the calculator name; it asks the registry in
`calculators/`:

* built in: `vasp` (reference), `espresso` (alias `qe`), `fhi-aims` (alias
  `aims`), the generic `ase` interface and `prophet_spin` (alias `prophet`,
  needs the external model - not used by the examples);
* any ASE calculator: `"calculator": "ase:ase.calculators.espresso.Espresso"`;
* a plugin: a module with a `calculators.base.CalculatorInterface` subclass
  decorated with `calculators.register`, listed in `calculator_plugins` (or in
  `AUTOMAG_CALCULATORS`).

An interface implements `write_input`, `run_command` and optionally
`read_energy`, `read_magnetic_moments`, `read_structure`, `is_converged`,
`result_writer`; capability flags (`supports_ldau`, `supports_noncollinear`,
`supports_relaxation`) turn unsupported modes into clear errors or a skip
(`on_unsupported: "skip"`).  See `docs/AGENT_GUIDE.md` for a template, and
`examples/qe`, `examples/fhi-aims` for complete projects.

## External codes

| code | used by | default command |
| --- | --- | --- |
| `enumlib` | `coll` | `enum.x`, `makeStr.py` |
| `VAMPIRE` | `monte_carlo` (`vampire`) | `vampire` |
| `ESpinS` | `monte_carlo` (`espins`) | `mc.x` |

```bash
./build.sh --external                  # download + compile into external/
./build.sh --external --vampire-path /opt/vampire/vampire-serial \
                      --espins-path  /opt/espins/mc.x   # register what you have
```

The result is `external/codes.json`, read at run time by `common/external.py`
(pre/post commands such as `module load` included).  `AUTOMAG_EXTERNAL_CODES`
points at another registry, `PIPELINE["external_codes"]` overrides single
entries.  A code that is missing only disables the step that needs it, with an
explanatory message.  Details: [docs/INSTALL.md §6](docs/INSTALL.md).

Relative paths in `codes.json` are resolved against **that file**, so a
registry written as

```json
{"enumlib": {"available": true, "enum": "bin/enum.x",
             "makestr": "bin/makeStr.py"}}
```

works both in a checkout (`external/bin/…`) and inside the compiled bundle
(`_internal/external/bin/…`), whatever directory the program was built in or
runs from; a `codes.json` next to the executable overrides the bundled one.
A `.py` program of an external code (`makeStr.py`) is run by the interpreter
that runs automag - in a frozen build by the executable itself
(`--run-helper`), so the target machine needs **no Python** and no absolute
interpreter path.  Put the binaries next to the registry (`external/bin/`) or
use only statically linked ones: `enum.x` built with `gfortran -static` needs
no MinGW DLLs.

## The bundled Prophet models

`models/prophet-v1-mag.pt` (energy model) and `models/prophet-v1-mag-head.pt`
(moment predictor) live in the automag checkout and are copied into the frozen
bundle, so `prophet_spin` works out of the box - no absolute paths in the
input file:

```python
"params": {"model_path": None, "device": "cpu"}   # None -> the bundled model
```

`PROPHET_MODEL` / `PROPHET_HEAD` / `PROPHET_DEVICE` override the defaults, and
an explicit `model_path` in the stage params always wins.  Without
`predict_moments` only the energy model is used; with it the head model predicts
the moments first (see `examples/prophet_moments/`).

The released weights are isotropic in the moment direction (energies of
`M || z` and `M || x` differ by less than 1e-6 eV), so `4_mae` with this model
returns MAE = 0.  That is why the default plan written by the bootstrap and the
`prophet/` example run `2_coll` only; `examples/prophet_mae/` shows how to run
the stages anyway (template for a direction-sensitive model) and VASP gives the
physical anisotropy.

## Paths and environment

| variable | meaning |
| --- | --- |
| `AUTOMAG_CODE_PATH` | where the sources live (set automatically) |
| `AUTOMAG_WORKDIR` | data root when the input file has no `workdir` |
| `AUTOMAG_PATH` | legacy: `2_coll`/`CalcFold` data root, used by the per-stage workflow |
| `AUTOMAG_EXTERNAL_CODES` | `codes.json` or the directory containing it |
| `AUTOMAG_CALCULATORS` | extra calculator plugin modules |
| `VASP_PP_PATH` | VASP pseudopotential library (for VASP runs) |
| `AUTOMAG_EXE` | compiled binary, used by `examples/*/run_pipeline.sh` |

## Build the executable

The Python sources need no compilation - this is only for a portable bundle.
Prerequisites: `pyinstaller` (and `ninja`, which `build.sh` uses):

```bash
conda install -c conda-forge ninja -y && python -m pip install pyinstaller
```

```bash
./build.sh                     # single file   -> dist/run_automag
./build.sh --onedir            # directory     -> dist/run_automag/ (recommended)
./build.sh --all               # external codes + binary
./build.sh --external          # only enumlib / VAMPIRE / ESpinS -> external/
python tools/build_executable.py --dry-run       # show the PyInstaller command
python tools/build_executable.py --no-prophet    # leave torch/prophet_spin out
python tools/build_executable.py --no-models     # prophet inside, checkpoints outside
```

The same code can be packaged five ways; they differ in the torch flavour and
in whether the Prophet checkpoints are shipped inside:

| build | size | prophet |
| --- | --- | --- |
| `tools/build_cpu_bundle.sh` → `run_automag-cpu-extmodels` | **834 MB** | CPU torch inside, checkpoints outside (`PROPHET_MODEL`/`PROPHET_HEAD`) |
| `tools/build_cpu_bundle.sh` → `run_automag-cpu` | 1.1 GB | CPU torch **and** checkpoints inside |
| `--onedir --name run_automag` | 5.7 GB | CUDA torch, checkpoints inside |
| `--onedir --name run_automag-extmodels --no-models` | 5.4 GB | CUDA torch inside, checkpoints outside |
| `--onedir --name run_automag-noprophet --no-prophet --no-models` | 359 MB | absent from the bundle; `AUTOMAG_HELPER_PYTHON` runs it externally |
| `--name run_automag-cpu-onefile` (single file) | **554 MB** | CPU torch, checkpoints, enumlib **and** an MSYS bash inside - one portable executable |

The CUDA wheels carry ~3 GB of GPU libraries that a CPU-only machine never
touches.  Building from a **CPU wheel of the same torch version** keeps the
numerics identical (verified: `4.3675` µB / `-67.00804901123047 eV` in both) and
takes the bundle from 5.7 GB to ~1.1 GB; dropping `torch/bin`'s test binaries
(-50 MB), stripping only `torch/lib/*.so` (-95 MB) and keeping the checkpoints
outside brings it to **834 MB**.  `tools/build_cpu_bundle.sh` prepares that
environment (venv, CPU torch, prophet packages) and runs both builds.

Do not strip the NumPy/SciPy stack (OpenBLAS, libgfortran): their wheels rely on
ELF segment alignment and stop loading after `strip`.

On Windows the same recipe is `tools\build_cpu_bundle.bat`, run from the Anaconda
Prompt of the automag environment.  It creates `%LOCALAPPDATA%\automag\cpuenv`,
installs the `win_amd64` CPU wheel (`AUTOMAG_TORCH_CPU`, fallback to
`download-r2.pytorch.org`), copies `prophet`/`prophet_spin` from the active conda
environment (`AUTOMAG_SOURCE_ENV` overrides it) and runs both builds.  Windows
has no `strip`, so the `.bat` produces the unstripped pair: ~1.2 GB with the
checkpoints and ~930 MB without them.

```bash
# on any machine with the same OS/arch, no python and no conda needed
env -i PATH=/usr/bin:/bin ./dist/run_automag/run_automag --dry-run --wait
env -i PATH=/usr/bin:/bin ./dist/run_automag/run_automag --wait
```

In a project directory the launchers take care of that:

```bash
cd my_project
AUTOMAG_EXE=/path/to/dist/run_automag/run_automag ./run_pipeline_compiled.sh
AUTOMAG_EXE=/path/to/dist/run_automag/run_automag ./run_pipeline_slurm_compiled.sh
```

The Prophet models travel with the bundle (`<bundle>/_internal/models/`), so
`calculator: prophet_spin` works with no extra file and no `model_path` - keep
`params` empty or set `"device": "cuda"` when the build has CUDA.  Building with
`--onedir` is recommended: a single-file build unpacks ~6 GB to a temporary
directory at every start.

See [docs/INSTALL.md §5](docs/INSTALL.md) for the full build notes.

### One portable file

```bat
tools\build_onefile.bat                    :: dist\run_automag-cpu-onefile.exe
python tools\build_executable.py --name run_automag-cpu-onefile
```

`--onefile` is the default of `tools/build_executable.py` (`--onedir` selects a
directory instead).  The result is a **single executable** with CPU torch, both
Prophet checkpoints and enumlib inside: copy it anywhere, run it from any
project directory, nothing else has to travel with it.

```bat
cd D:\projects\my_run
D:\tools\run_automag-cpu-onefile.exe --wait
```

Results (`CalcFold/`, the stage directories, the state file) go to the working
directory, never next to the executable, so one file serves every project.

Two differences from the directory bundle matter:

* **Start-up cost.** PyInstaller unpacks the archive into `%TEMP%` at every
  start (measured on this machine: **~55 s** per process for the 546 MB file),
  and every calculation helper (`--run-helper`) is a separate process that
  unpacks again: one `coll` configuration costs **~61 s** wall time, the whole
  5-configuration `examples/prophet` took **6 min 48 s** (directory bundle:
  ~5 min).  Use the directory bundle (`tools\build_cpu_bundle.bat`) for long
  production runs and the single file to hand the program to someone else;
  `AUTOMAG_HELPER_PYTHON` lets a machine with its own Python + torch skip the
  helper unpacking entirely.
* **Overrides next to the executable.** An `external/codes.json` next to the
  `.exe` takes precedence over the bundled registry (its relative paths resolve
  against that file), so a different enumlib/VAMPIRE can be registered without
  rebuilding; `PROPHET_MODEL`/`PROPHET_HEAD` behave as usual.  A one-file build
  cannot be slimmed after the fact, so `--no-models` (checkpoints outside) and
  `--no-prophet` (no torch) are the ways to make it smaller.

#### On Linux

The same recipe works:

```bash
python tools/build_executable.py --name run_automag-onefile   # --onefile is the default
# -> dist/run_automag-onefile, 626 MB on the build machine
```

That single file carries the Python stack, CPU torch, both Prophet checkpoints,
`enumlib` (`enum.x` + `makeStr.py`) and VAMPIRE, **plus the Fortran runtime they
need** (`libgfortran.so.5`, `libquadmath.so.0`, `libgcc_s.so.1`).  `ldd` on the
result is what a portable Linux program may depend on:

```
libdl.so.2  libz.so.1  libpthread.so.0  libc.so.6  ld-linux-x86-64.so.2
```

No conda, no compiler, no `external/` checkout, no `gfortran` on the target
machine.  Verified end to end with `env -i PATH=/usr/bin:/bin` in a directory
that held nothing but `structure.vasp`: the default plan was written, `enumlib`
enumerated the configurations, five `prophet_spin` energies were computed
(`fm1 -66.42`, `afm1 -67.05`, `nm -59.64 eV`), `CalcFold/Fe4O6_singlepoint_prophet_spin.txt`
was produced and the VAMPIRE run started from the bundled binary.

How it stays independent — three things the build does and one it avoids:

* `tools/build_external.py` copies every registered code **and the libraries it
  links against** into `external/bin/`, rewrites the ELF rpath to `$ORIGIN`
  (`patchelf`; without it a binary compiled inside conda carries a
  `DT_RPATH` to the conda prefix that the loader prefers over
  `LD_LIBRARY_PATH`) and records the entry as `bin/enum.x` in `codes.json`, so
  the registry resolves inside the bundle instead of pointing at the checkout
  it was built in.  Re-run `python tools/build_external.py --offline` to make an
  existing installation portable without recompiling anything;
* the models are bundled (`--no-models` turns that off) and a model path that
  points inside the unpacked bundle is **not** written into `params.json`: a
  job started later resolves the checkpoint in its own copy;
* a detached job does **not** inherit `_MEIPASS2`, so it unpacks its own copy of
  the archive instead of using the directory of a parent that will exit and
  delete it.  This is what makes `--once` work with a one-file build; the price
  is one unpack (~50 s here) per job, so a directory bundle is still faster for
  production runs.

### Running the bundle (Windows)

An `--onedir` bundle is **a directory, not a single file**: the executable needs
the `_internal` tree next to it.  Copy the executable alone and it dies with

```
[PYI-xxxx:ERROR] Failed to load Python DLL '<dir>\_internal\python312.dll'
LoadLibrary: the specified module could not be found
```

because PyInstaller resolves `_internal` relative to the executable.  Either run
the binary where it was built, with the project directory as the working
directory, or copy the whole `dist\run_automag-cpu\` folder:

```bat
cd D:\projects\my_run
D:\path\to\automag2\dist\run_automag-cpu\run_automag-cpu.exe --wait
```

The pipeline writes `CalcFold/`, the stage directories and the state file into
the **working directory**, never next to the binary, so one bundle can serve any
number of projects.

Two Windows prerequisites:

* **A POSIX shell.** Every command automag builds is a POSIX shell line
  (`cd ... && export ...`) and every job script starts with `#!/bin/bash`.
  `cmd.exe` rejects `export`, so the shell is looked up explicitly: `bash`/`sh`
  on `PATH`, then `%ProgramFiles%\Git\bin\bash.exe`.  `AUTOMAG_SHELL`
  overrides the search; without Git for Windows the job stops with a clear
  message.  The stage's own submission path (`submit_pending_*.sh`,
  `run_all_*.sh`, `cp`/`mv`/`rm` around the job directories) uses the same
  shell or `shutil`, so it works with or without `--wait`.
  WSL's `bash.exe` (`C:\Windows\System32\bash.exe`, and the Store stub in
  `…\WindowsApps\`) is deliberately **skipped**: it sees the drives as
  `/mnt/<letter>`, so `cd 'D:\project'` fails there.  If only that launcher is
  present automag stops with a message telling you to install Git for Windows
  or to set `AUTOMAG_SHELL`.

* **The shell travels with the bundle.** `tools/build_executable.py` stages a
  minimal MSYS tree (bash + `touch/rm/cp/mv/mkdir/chmod/sed/grep/…` + the
  five `msys-*.dll` they need, **10.9 MiB** / 27 programs; Git for Windows
  2.37.3 on this machine) from the local Git
  for Windows or MSYS2 installation into `<bundle>/external/shell/` and
  `posix_shell()` prefers it over anything on the machine.  A one-file build
  therefore runs its job scripts on a PC without Git, without WSL games and
  with exactly the shell it was tested with.  `--shell-source <root>` chooses
  the installation to copy from, `--no-shell` leaves it out (the machine's
  bash is used).  Those binaries are GPL/GPLv2: whoever redistributes such a
  bundle has to ship their sources or a written offer alongside it.
* **enumlib for `coll`.** `2_coll` needs `enum.x` (the structures come from
  enumlib's labelings) and `makeStr.py` (POSCAR writer); pymatgen's
  `MagneticStructureEnumerator` falls back to enumlib too, so there is no
  pure-Python substitute.  Compile both and register them in
  `external/codes.json` with **relative** paths - they resolve against that
  file's directory, so the same registry works in the checkout and inside the
  bundle:

  ```json
  {"enumlib": {"available": true,
                "enum": "bin/enum.x",
                "makestr": "bin/makeStr.py",
                "python": "D:/miniconda3/envs/automag/python.exe"}}
  ```

  `external/bin/enum.x` builds on Windows with MinGW gfortran (link with
  `-static`, otherwise the MinGW DLLs must travel with it) and `makeStr.py`
  needs only numpy.  `tools/build_executable.py` copies `external/codes.json`
  and `external/bin/` into the bundle.  Without enumlib `2_coll` says so and
  stops; the other stages are unaffected.

## Examples and tests

```bash
cd examples/vasp && python ../../run_automag.py --dry-run --wait
```

`examples/` contains `vasp`, `qe`, `fhi-aims`, `pymatgen_enumeration`,
`prophet` (Prophet-V1-Mag instead of DFT), the mixed setups
`mixed_fhi_aims_vasp` / `mixed_qe_vasp`, and `remote_vasp`,
`remote_fhi_aims`, `remote_qe`, which run `2_coll` on another machine
(`PIPELINE["hosts"]`); `examples/README.md` explains them and their launchers.

DFT-free test suites (`tools/`):

| test | what it checks |
| --- | --- |
| `smoke_test.py` | calculators, `reuse`/`skip` policies, external-code wiring |
| `execution_test.py` | `--once` barrier, resuming, parallel limit, config change reset, SLURM/PBS launcher, remote host |
| `mae_chain_test.py` | the complete `1_submit → 2_plot → 3_submit → 4_plot` chain and the parameter sweep, with synthetic VASP output |

## Legacy per-stage workflow

The old way of running each stage by hand still works: edit `input.py` in
`0_conv_tests/`, `2_coll/`, ... and run `1_submit.py` / `2_plot_results.py`
with `AUTOMAG_PATH` and (optionally) FireWorks pointing at your MongoDB
launchpad.  The stage scripts are the same ones the pipeline starts, so results
are interchangeable.  New projects should use the pipeline — it replaces the
manual `qlaunch`/`sbatch` bookkeeping described in older revisions of this
README.

## License and citation

See the repository for the license.  If you use automag in a publication,
please cite the project as described there.