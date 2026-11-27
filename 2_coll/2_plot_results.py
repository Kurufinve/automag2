"""
automag.2_coll.2_plot_results
=============================

Script which plots results of magnetic relaxations.

.. first codeauthor:: Michele Galasso <m.galasso@yandex.com>
.. second codeauthor:: Daniil Poletaev <poletaev.dan@gmail.com>
"""

# default values for some input variables
use_fireworks = True
calculator = 'vasp'
create_cc_input = True # if create input.py for coupling constants calculation in 3_monte_carlo folder
# create_mae_input = True # if create input.py for MAE calculation in 4_mae folder
struct_suffix = ''

import os,sys

cwd = os.getcwd()

from common.input_loader import apply_stage_input

apply_stage_input(globals())


import json
import shutil
import glob
import tarfile
import numpy as np
import matplotlib.pyplot as plt

from copy import copy
from ase.io import read
from pymatgen.core.structure import Structure
from pymatgen.symmetry.analyzer import SpacegroupAnalyzer


def _element_counts(formula):
    """Element -> count of a formula string (``Fe8O12`` -> ``{'Fe': 8, 'O': 12}``)."""
    import re

    counts = {}
    for element, number in re.findall(r"([A-Z][a-z]?)(\d*)", formula):
        if not element:
            continue
        counts[element] = counts.get(element, 0) + (int(number) if number else 1)
    return counts


def _reduced(formula):
    """Element counts reduced to the smallest integers (``Fe8O12`` -> ``Fe2O3``)."""
    from math import gcd

    counts = _element_counts(formula.replace(" ", ""))
    if not counts:
        return {}
    divisor = 0
    for value in counts.values():
        divisor = gcd(divisor, value)
    divisor = divisor or 1
    return {element: value // divisor for element, value in counts.items()}


def result_tables(calcfold, structure, struct_suffix, calculator):
    """All result tables of the stage, one per calculated cell.

    ``2_coll`` enumerates the input cell *and*, when ``supercell_size > 1``,
    the supercell; ``common/write_output_ase.py`` names each table after the
    formula of the cell it wrote, so one run leaves
    ``Fe4O6_singlepoint_<calc>.txt`` *and* ``Fe8O12_singlepoint_<calc>.txt``.
    Reading a single hard-coded name silently dropped the supercell half of the
    run and the setting loop below then died on an empty energy list
    (``min() iterable argument is empty``).
    """
    suffix = f"_singlepoint_{calculator}.txt"
    target = _reduced(structure.formula)
    selected = []
    if not os.path.isdir(calcfold):
        return selected
    for name in sorted(os.listdir(calcfold)):
        if not name.endswith(suffix):
            continue
        formula = name[:-len(suffix)]
        if struct_suffix and formula.endswith(struct_suffix):
            formula = formula[:-len(struct_suffix)]
        if _reduced(formula) != target:
            continue
        selected.append(os.path.join(calcfold, name))
    return selected



def better_sort(state):
    if state[0] == 'nm':
        return 'aa'
    elif state[0][:2] == 'fm':
        return 'aaa' + f'{int(state[0][2:]):3d}'
    else:
        return state[0][:3] + f'{int(state[0][3:]):3d}'


# take care of the case when lower_cutoff has not been specified
if 'lower_cutoff' not in globals():
    lower_cutoff = 0

# setting default tolerance in determining if magmoms can be considered the same
if 'tolerance' not in globals():
    tolerance = 0.08

# create an ase atoms object
rel_path_to_poscar = '/geometries/' + poscar_file
path_to_automag = os.environ.get('AUTOMAG_PATH')
path_to_poscar = path_to_automag + rel_path_to_poscar
atoms = read(path_to_poscar)

# get the multiplicities of each Wyckoff position
structure = Structure.from_file(path_to_poscar)
analyzer = SpacegroupAnalyzer(structure)
symmetrized_structure = analyzer.get_symmetrized_structure()
multiplicities = np.array([len(item) for item in symmetrized_structure.equivalent_indices])

# path to results file with data
calcfold = os.path.join(os.environ.get('AUTOMAG_PATH'), 'CalcFold')
output_files = result_tables(calcfold, structure, struct_suffix, calculator)
if not output_files:
    raise IOError(
        f"No '*_singlepoint_{calculator}.txt' table for {structure.formula}"
        f"{struct_suffix} in {calcfold}: the calculations did not finish?")

trials_path = f"trials"

formula_calculator_template = f"{structure.formula.replace(' ','')}{struct_suffix}_{calculator}"


# exit if no trials folder
if not os.path.isdir(trials_path):
    print (f"No trials folder found. Seeking for trials_{structure.formula.replace(' ','')}{struct_suffix} folder")
    trials_path = f"trials_{structure.formula.replace(' ','')}{struct_suffix}"

    if not os.path.isdir(trials_path):
        print (f"No trials_{structure.formula.replace(' ','')} folder found. Seeking for {formula_calculator_template}/trials_{structure.formula.replace(' ','')}{struct_suffix} folder")
        trials_path = f"{formula_calculator_template}/trials_{structure.formula.replace(' ','')}{struct_suffix}"

        if not os.path.isdir(trials_path):
            raise IOError(f"No {formula_calculator_template}/trials_{structure.formula.replace(' ','')}{struct_suffix} folder found.")

# read lines - one table per calculated cell (input cell and supercells)
lines, maginfos, presents = [], [], []
for output_file in output_files:
    print(f'Reading energies and mamgoms from file {output_file}')
    with open(output_file, 'rt') as f:
        for line in f:
            if line[0] != ' ':
                presents.append(line.split()[0])
                lines.append(line)
            else:
                maginfos.append(line)

data = {}
setting = 1
not_found = []
while os.path.isfile(f"{trials_path}/configurations{setting:03d}.txt"):
    with open(f"{trials_path}/configurations{setting:03d}.txt", 'rt') as f:
        for line in f:
            values = line.split()
            init_state = values[0]
            if init_state in presents:
                dct = {
                    'setting': setting,
                    'init_spins': [int(item) for item in values[1:]],
                }
                data[init_state] = dct
            else:
                not_found.append(init_state)
    setting += 1

# keep the maximum value of setting
max_setting = copy(setting)

# extract the results
red = []
not_converged = []
all_final_magmoms = []
for line, maginfo in zip(lines, maginfos):
    values = line.split()
    init_state = values[0]

    if init_state not in data:
        # a result without a configuration line in trials_* - nothing to plot
        if init_state not in not_found:
            not_found.append(init_state)
        continue

    if values[-4].split('=')[1] == 'NONCONVERGED':
        not_converged.append(init_state)
        data.pop(init_state, None)
    else:
        initial, final = maginfo.split('final_magmoms=')
        initial = initial[initial.index('[') + 1:initial.index(']')]
        final = final[final.index('[') + 1:final.index(']')]
        initial = np.array(initial.split(), dtype=float)
        final = np.array(final.split(), dtype=float)

        all_final_magmoms.extend(final.tolist())

        # exclude low-spin configurations
        flag = False
        mask = np.nonzero(initial)
        if np.all(np.abs(final[mask]) > lower_cutoff) or init_state == 'nm':
            flag = True

        magnification = len(initial) // sum(multiplicities)
        current_multiplicities = magnification * multiplicities

        start = 0
        kept = True
        for multiplicity in current_multiplicities:
            w_initial = initial[start:start + multiplicity]
            w_final = final[start:start + multiplicity]
            start += multiplicity

            if not np.any(w_initial):
                if np.any(np.around(w_final)):
                    kept = False
            else:
                prod = np.multiply(np.sign(w_initial), w_final)
                # if prod.max() - prod.min() > 0.08:
                if prod.max() - prod.min() > tolerance:
                    kept = False

        if kept and flag:
            data[init_state]['kept_magmoms'] = True
        else:
            data[init_state]['kept_magmoms'] = False
            red.append(init_state)

        data[init_state]['energy'] = float(values[-1].split('=')[1]) / len(initial)     # energy per atom

if len(red) != 0:
    print(f"The following {len(red)} configuration(s) did not keep the original magmoms and will be marked in red "
          f"on the graph: {', '.join(red)}")
if len(not_converged) != 0:
    print(f"The energy calculation of the following {len(not_converged)} configuration(s) did not converge and will "
          f"not be shown on the graph: {', '.join(not_converged)}")
if len(not_found) != 0:
    print(f"The following {len(not_found)} configuration(s) reported an error during energy calculation and will "
          f"not be shown on the graph: {', '.join(not_found)}")

plt.hist(np.abs(all_final_magmoms), bins=40)
plt.savefig('spin_distribution.png')

setting = 1
final_states = []
final_setting = setting
final_energies = []
final_min = np.inf
while setting < max_setting:
    current_states = []
    current_energies = []
    for init_state, value in data.items():
        if init_state != 'nm' and value['setting'] == setting and value['kept_magmoms']:
            current_states.append(np.sign(value['init_spins']).tolist())
            current_energies.append(value['energy'])
    # a setting can be empty: its configurations may have failed to converge,
    # lost their moments, or belong to a cell whose table was not written
    if current_energies and min(current_energies) < final_min:
        final_setting = setting
        final_states = current_states
        final_energies = current_energies
        final_min = min(current_energies)
    setting += 1

if not final_energies:
    raise RuntimeError(
        "2_coll found no usable configuration: every setting is either empty, "
        "non-converged or lost its magnetic moments (see the messages above).")

# filter out configurations containing NM states
tc_states = []
tc_energies = []
for state, energy in zip(final_states, final_energies):
    if 0 not in state:
        tc_states.append(state)
        tc_energies.append(energy)

# write states to file
with open(f"{formula_calculator_template}_states{final_setting:03d}.txt", 'wt') as f:
    json.dump(tc_states, f)

# write energies to file
with open(f"{formula_calculator_template}_energies{final_setting:03d}.txt", 'wt') as f:
    json.dump(tc_energies, f)

# copy setting file with geometry
shutil.copy(f"{trials_path}/setting{final_setting:03d}.vasp", f"./{formula_calculator_template}_setting{final_setting:03d}.vasp")

# extract values for plot
bar_labels = []
energies = []
kept_magmoms = []
for key, value in sorted(data.items(), key=better_sort):
    bar_labels.append(key)
    energies.append(value['energy'])
    kept_magmoms.append(value['kept_magmoms'])

energies = np.array(energies)
kept_magmoms = np.array(kept_magmoms)

# energies from eV/atom to meV/atom
energies *= 1000

# normalize energies for plot
energies -= min(energies)
toplim = max(energies) * 1.15
bottomlim = -0.1 * max(energies)

energies += 0.1 * max(energies)
x_axis = np.arange(1, len(energies) + 1)

# split into chunks if too many configurations
n_chunks = len(energies) // 14 + 1
x_axis_split = np.array_split(x_axis, n_chunks)
energies_split = np.array_split(energies, n_chunks)
kept_magmoms_split = np.array_split(kept_magmoms, n_chunks)
bar_labels_split = np.array_split(bar_labels, n_chunks)

for i, (X, Y, kept_magmoms_chunk, bar_labels_chunk) in \
        enumerate(zip(x_axis_split, energies_split, kept_magmoms_split, bar_labels_split)):
    # increase matplotlib pyplot font size
    plt.rcParams.update({'font.size': 20})

    # set figure size
    plt.figure(figsize=(16, 9))

    # plot results
    plt.bar(X[~kept_magmoms_chunk], Y[~kept_magmoms_chunk], bottom=bottomlim, color='r')
    plt.bar(X[kept_magmoms_chunk], Y[kept_magmoms_chunk], bottom=bottomlim, color='b')

    # label bars
    ax = plt.gca()
    rects = ax.patches
    rects = sorted(rects, key=lambda x: x.get_x())
    for bar_label, rect in zip(bar_labels_chunk, rects):
        height = rect.get_height()
        ax.text(rect.get_x() + rect.get_width() / 2, height + 0.85 * bottomlim, bar_label,
                fontsize='medium', ha='center', va='bottom', rotation='vertical')

    # label axes
    plt.xlabel('configurations')
    plt.ylabel(f'relative energy (meV/atom)')
    plt.xticks(X)
    plt.ylim(top=toplim)

    # save or show bar chart
    plt.savefig(f"{formula_calculator_template}_stability{i + 1:02d}.png", bbox_inches='tight')
    plt.close()

print(f'The most stable configuration is {bar_labels[np.argmin(energies)]}.')
with open(f'{formula_calculator_template}_most_stable_configuration.txt','w') as f:
    f.write(bar_labels[np.argmin(energies)])

with open(f'{formula_calculator_template}_configurations_stability_ascending.txt','w') as f:
    # ``energies`` above are shifted for the plot (min -> 0.1*max); the table
    # must keep the physical scale: relative energy per atom, minimum = 0.
    raw = np.array([data[label]['energy'] for label in bar_labels]) * 1000
    relative = raw - raw.min()
    for i in np.argsort(relative):
        f.write(f'{bar_labels[i]} {relative[i]}\n')



if np.logical_not(kept_magmoms[np.argmin(energies)]):
    print('WARNING: values of initial and final magnetic moments of the most stable configuration '
          'significantly differ.')


# moving files and figures into a separate folder.  shutil instead of
# os.system("cp/mv/mkdir"): those are shell builtins/programs that do not exist
# in cmd.exe, so the files silently stayed in place on Windows.
result_dir = formula_calculator_template
os.makedirs(result_dir, exist_ok=True)
shutil.copy2('input.py', os.path.join(result_dir, f'input_{calculator}.py'))
for pattern in (f"{formula_calculator_template}_stability*.png",
                f"{formula_calculator_template}_setting*.vasp",
                f"{formula_calculator_template}_energies*.txt",
                f"{formula_calculator_template}_states*.txt",
                f"{formula_calculator_template}_most_stable_configuration.txt",
                f"{formula_calculator_template}_configurations_stability_ascending.txt"):
    for path in sorted(glob.glob(pattern)):
        shutil.move(path, os.path.join(result_dir, os.path.basename(path)))
trials_own = f"trials_{structure.formula.replace(' ','')}"
if os.path.isdir(trials_own):
    shutil.move(trials_own, os.path.join(result_dir, os.path.basename(trials_own)))

# archiving the folder
with tarfile.open(f"{formula_calculator_template}.tar.gz", "w:gz") as archive:
    archive.add(result_dir)
