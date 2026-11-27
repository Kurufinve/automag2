"""
automag.3_monte_carlo.4_run_ESpinS.py
======================================

Script which runs ESpinS for Monte Carlo simulation.

.. codeauthor:: Michele Galasso <m.galasso@yandex.com> and Daniil Poletaev <d.poletaev@skoltech.ru>
"""

# default values for some input variables
calculator = 'vasp'
struct_suffix = ''
script_header = '#!/bin/bash'


import os,re,sys

cwd = os.getcwd()

from common.input_loader import apply_stage_input

apply_stage_input(globals())

import numpy as np

from ase.io import read
from pymatgen.core.structure import Structure

from common.results import find_trials_dir, resolve_configuration
from common.magnetic import resolve_magnetic_elements

# full path to poscar file
rel_path_to_poscar = '/geometries/' + poscar_file
path_to_automag = os.environ.get('AUTOMAG_PATH')
path_to_poscar = path_to_automag + rel_path_to_poscar
input_structure = Structure.from_file(path_to_poscar)

formula = input_structure.formula.replace(' ','')
path_to_automag = os.environ.get('AUTOMAG_PATH')
# The collinear results may have been produced with a different calculator
# than the one used here (mixed-calculator pipeline).
coll_calculator = globals().get('coll_calculator') or calculator
configuration = resolve_configuration(
    configuration, path_to_automag, formula, struct_suffix, coll_calculator)
path_to_trials = str(find_trials_dir(
    path_to_automag, formula, struct_suffix, coll_calculator))
print(f'Path to trials: {path_to_trials}')


setting = 1
magmom = None
while os.path.isfile(f'{path_to_trials}/configurations{setting:03d}.txt'):
    with open(f'{path_to_trials}/configurations{setting:03d}.txt', 'rt') as f:
        for line in f:
            values = line.split()
            if values[0] == configuration:
                magmom = [int(item) for item in values[1:]]
                break
        if magmom is not None:
            break
    setting += 1

if magmom is None:
    raise IOError(f'configuration {configuration} not found.')

from common.external import require, shell_command

# assigning default values for parameters of biquadratic and Dzyalozhinskii-Moriya interactions
if 'Ham_bij' not in globals():
    Ham_bij = False
else:
    if "Shells_bij" not in globals:
        Shells_bij = len(coupling_constants)
if 'Ham_dij' not in globals():
    Ham_dij = False
else:
    if "Shells_dij" not in globals:
        Shells_dij = len(coupling_constants)

# get materials from magmom
materials = [0 if item >= 0 else 1 for item in magmom]

# create a pymatgen Structure object
structure = Structure.from_file(f'{path_to_trials}/setting{setting:03d}.vasp')

# assigning seedname for ESpinS
atoms = read(f'{path_to_trials}/setting{setting:03d}.vasp')
chemical_formula = atoms.get_chemical_formula(mode='metal')

seedname = f"{chemical_formula}_{configuration}"

# find out which atoms are magnetic: 'magnetic_atoms' is optional and
# otherwise derived from spin_values / pymatgen's DEFAULT_MAGMOMS.
magnetic_atoms = resolve_magnetic_elements(
    structure, globals().get('spin_values'), globals().get('magnetic_atoms'))
for element in structure.composition.elements:
    element.is_magnetic = element.name in magnetic_atoms
print(f'Magnetic elements: {magnetic_atoms}')

non_magnetic_atoms = [element.symbol for element in structure.composition.elements if not element.is_magnetic]
structure.remove_species(non_magnetic_atoms)
print('Magnetic part of the structure')
print(structure)
center_indices, point_indices, offset_vectors, distances = structure.get_neighbor_list(cutoff_radius)


# get thresholds for comparing atomic distances
thresholds = [(a + b) / 2 for a, b in zip(distances_between_neighbors[:-1], distances_between_neighbors[1:])]
thresholds = [0.0] + thresholds + [100.0]

try:
    os.mkdir('espins')
except:
    pass

# get translation vectors for structure
vecs = structure.lattice.matrix

# write ESpinS inp1 file for 1st initialization step
with open(f'espins/{seedname}.inp1.mcin', 'w') as f:
    # print unit cell vectors for ESpinS inp1 file
    f.write('Begin unit_cell_cart\n')
    f.write(' Ang\n')
    f.write(f'{vecs[0][0]:12.8f}  {vecs[0][1]:12.8f}  {vecs[0][2]:12.8f}\n')
    f.write(f'{vecs[1][0]:12.8f}  {vecs[1][1]:12.8f}  {vecs[1][2]:12.8f}\n')
    f.write(f'{vecs[2][0]:12.8f}  {vecs[2][1]:12.8f}  {vecs[2][2]:12.8f}\n')
    f.write('End unit_cell_cart\n')

    # print fractional coordinates for ESpinS inp1 file
    f.write('Begin atoms_frac\n')
    for i, site in enumerate(zip(structure.sites,magmom)):
        label = structure.sites[i].label
        fc = structure.sites[i].frac_coords
        m = magmom[i]
        f.write(f'{label} {fc[0]: 12.8f}   {fc[1]: 12.8f}   {fc[2]: 12.8f} {m: 5.3f}\n')
    f.write('End atoms_frac\n')


    f.write(f'Shells_jij = {len(coupling_constants)}')

# The ESpinS executable comes from the input file or from external/codes.json
# (written by './build.sh --external'), including the pre/post commands such as
# a module load or a conda activation.
espins_run_command = globals().get('espins_run_command') or shell_command('espins')
require('espins', 'the ESpinS Monte Carlo (3_monte_carlo)')

# run 1st initialization step before mc simulation in ESpinS
subprocess.run(f"{espins_run_command} -inp1 {seedname}", shell=True, cwd="espins")

# read ESpinS inp2 file for 2nd initialization step for editing 
with open(f'espins/{seedname}.inp2.mcin', 'r') as f:
    inp2_old = f.readlines()

inp2_new = []
# find ?????? in inp2.mcin file and replace them with Jij parameters from input.py
write_jij = False
i_jij = 0 # starting index of jij
for line in inp2_old:
    if "Begin Parameters_Jij" in line:
        write_jij = True
        inp2_new.append(line)
    elif "End Parameters_Jij" in line:
        write_jij = False
        inp2_new.append(line)
    else:
        if write_jij:
            newline = line.replace('??????',str(coupling_constants[i_jij]/1.60218e-19))
            inp2_new.append(newline)
            i_jij += 1
        else:
            inp2_new.append(line)

# write ESpinS inp2 file for 2nd initialization step
with open(f'espins/{seedname}.inp2.mcin', 'w') as f:
    f.writelines(inp2_new)

# run 2nd initialization step before mc simulation in ESpinS
subprocess.run(f"{espins_run_command} -inp2 {seedname}", shell=True, cwd="espins")


def apply_espins_temperatures(path, fallback_text=""):
    """Set ``tem_start`` / ``tem_end`` / ``tems_num`` in the ESpinS MC input.

    ESpinS takes the temperature scan from ``<seedname>.mcin``.  Values that the
    stage does not set are kept as they are (or as ESpinS defaults when the file
    is created here); returns True when the file was written.
    """
    start = globals().get("temperature_start")
    end = globals().get("temperature_end")
    step = globals().get("temperature_step")
    points = globals().get("temperature_points")
    if start is None and end is None and points is None:
        return False
    start = 25.0 if start is None else float(start)
    end = 75.0 if end is None else float(end)
    if points is None:
        step = 1.0 if step is None else float(step)
        points = max(1, int(round((end - start) / step)) + 1)
    points = int(points)

    path = Path(path)
    text = path.read_text() if path.is_file() else fallback_text
    values = {"tem_start": start, "tem_end": end, "tems_num": points}
    for key, value in values.items():
        number = f"{value:g}"
        pattern = re.compile(rf"^(\s*{key}\s*=\s*)(\S+)", re.MULTILINE)
        if pattern.search(text):
            text = pattern.sub(lambda match: match.group(1) + number, text)
        else:
            text = text.rstrip("\n") + f"\n {key} = {number}\n"
    path.write_text(text)
    print(f"ESpinS temperature range: {start:g} -> {end:g} K "
          f"in {points} point(s)")
    return True


mcin_path = f'espins/{seedname}.mcin'
inp2_path = f'espins/{seedname}.inp2.mcin'
fallback = ''
if not os.path.isfile(mcin_path) and os.path.isfile(inp2_path):
    # ESpinS did not produce the run input yet - start from inp2, which already
    # holds the cell, the atoms and the Jij block.
    with open(inp2_path, 'rt') as f:
        fallback = f.read()
    print(f'WARNING: {mcin_path} not found, deriving it from {inp2_path}')
apply_espins_temperatures(mcin_path, fallback)

# write the command for running the Monte-Carlo simulation that should be executed separately
with open(f'espins/run_mc.sh', 'w') as f:
    if 'script_header' in locals():
        f.write(script_header)
        f.write('\n')
    else:
        f.write('#!/bin/bash\n')
    f.write(f'{espins_run_command} {seedname}')
