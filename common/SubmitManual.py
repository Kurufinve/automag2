"""
automag.common.SubmitManual
=============================

Class which takes care of writing input files for ab initio calculations.

.. codeauthor:: Daniil Poletaev <poletaev.dan@gmail.com>
"""

import numpy as np
import shlex

import json
from copy import copy
from ase.io import read
from typing import Union
from itertools import product
import os
import shutil
import subprocess
from ase.calculators.vasp import Vasp
from pymatgen.core.periodic_table import Element

from pymatgen.io.vasp.outputs import Oszicar

from common.paths import (code_root, data_root, frozen, helper_command,
                         script_argv, script_launcher)
from calculators import get_calculator

#: ``run_all_*.sh`` scripts written by this process -> queued submit commands.
#: Module level because one stage run creates one SubmitManual per state but the
#: states share a single submit script.
_SUBMIT_BUFFERS = {}
#: Number of commands of each script that were already launched.
_SUBMITTED_COUNTS = {}


def _cd_line(directory, *parts):
    """``cd`` into a job directory with the path quoted.

    An unquoted path breaks the job script as soon as the project directory
    contains a space (``.../Automag examples/prophet``), which is common on
    Windows and legal on Linux.
    """
    target = "/".join([str(directory)] + [str(part) for part in parts])
    return f"cd {shlex.quote(target)}\n"


def reset_submission_state():
    """Forget the buffered submit commands (used between in-process steps).

    The buffers are module level because one stage run creates one
    ``SubmitManual`` per configuration.  A step executed inside the automag
    process therefore has to clear them, otherwise the second run of the same
    stage in one process would believe everything was already submitted.
    """
    _SUBMIT_BUFFERS.clear()
    _SUBMITTED_COUNTS.clear()


# from common.utilities import atoms_to_encode #, VaspCalculationTask, WriteOutputTask, WriteChargesTask

def fmt_kpts(kpts):
    """Compact label for a k-point specification (scalar or explicit mesh).

    A scalar is interpreted by ASE/VASP as the ``Auto`` length R_k (which is
    equivalent to ``KSPACING = 2*pi/R_k``), an explicit mesh is written as
    ``15x15x15`` so that it can be used in directory names.
    """
    if isinstance(kpts, (list, tuple)):
        return 'x'.join(str(k) for k in kpts)
    return str(kpts)


class SubmitManual(object):
    def __init__(self, poscar_file: str, mode: str, fix_params: dict, magmoms: list, struct_suffix = '', 
                 encut_values: Union[list, range] = None, sigma_values: Union[list, range] = None,
                 kpts_values: Union[list, range] = None, pert_values: Union[list, range] = None,
                 Nth = None, Nph = None, N_MAE = None, MAE_x = None, MAE_y = None, MAE_z = None, use_symmetries = False,
                 name: str = None, dummy_atom: str = None, dummy_position: int = None, 
                 calculator: str = 'vasp', jobheader: str = '#!/bin/bash', calculator_command: str = None,
                 environment_activate: str = None, environment_deactivate: str = None,
                 parallel_over_configurations = True, auto_submit: bool = None,
                 mae_tag: str = ''):
        if mode == 'encut':
            assert encut_values is not None
            assert sigma_values is None
            assert kpts_values is None
            assert pert_values is None
            assert dummy_atom is None
            assert dummy_position is None
            self.var_params = product(encut_values)
        elif mode == 'kgrid':
            assert encut_values is None
            assert sigma_values is not None
            assert kpts_values is not None
            assert pert_values is None
            assert dummy_atom is None
            assert dummy_position is None
            self.var_params = product(sigma_values, kpts_values)
        elif mode == 'perturbations':
            assert encut_values is None
            assert sigma_values is None
            assert kpts_values is None
            assert pert_values is not None
            assert dummy_atom is not None
            assert dummy_position is not None
            self.var_params = []
        elif mode in ('singlepoint', 'relax'):
            assert encut_values is None
            assert sigma_values is None
            assert kpts_values is None
            assert pert_values is None
            assert dummy_atom is None
            assert dummy_position is None
            self.var_params = []
        elif mode == 'mae_theta_phi':
            assert Nth is not None
            assert Nph is not None
            self.var_params = []
        elif mode == 'mae_curve':
            assert N_MAE is not None
            assert MAE_x is not None
            assert MAE_y is not None
            assert MAE_z is not None
            self.var_params = []
        else:
            raise ValueError(f'Value of mode = {mode} not understood.')

        if mode == 'encut':
            self.energy_convergence = True
        else:
            self.energy_convergence = False

        self.magmoms = np.array(magmoms)
        self.mode = mode
        self.fix_params = fix_params
        self.poscar_file = poscar_file
        self.name = name
        self.struct_suffix = struct_suffix
        self.pert_values = pert_values
        self.dummy_atom = dummy_atom
        self.dummy_position = dummy_position
        self.Nth = Nth
        self.Nph = Nph
        self.N_MAE = N_MAE # number of points on MAE curve (from lowest energy SAXIS to highest energy SAXIS)
        self.MAE_x = MAE_x 
        self.MAE_z = MAE_z 
        self.MAE_y = MAE_y 
        self.use_symmetries = use_symmetries # if using crystal symmetries for MAE calculations
        # suffix distinguishing the parameter sets of an MAE convergence study
        self.mae_tag = mae_tag or ''
        self.calculator = calculator
        # Resolve the code interface once; every code-specific action below
        # goes through it instead of checking the calculator name.
        self.interface = get_calculator(calculator, params=fix_params, command=calculator_command)
        # Stage scripts use "mpirun vasp_std" as their historical default.
        # For other calculators that default is meaningless, so let the
        # interface provide the command instead.
        if calculator_command == "mpirun vasp_std" and self.interface.name != "vasp":
            # The interface was built with that command above, so it has to be
            # dropped there too - otherwise run_command() hands the vasp
            # default straight back and every non-VASP job runs "mpirun
            # vasp_std" (prophet_spin, QE, FHI-aims, ...).
            calculator_command = None
            if getattr(self.interface, "command", None) == "mpirun vasp_std":
                self.interface.command = None
        # The writer emits the header verbatim followed by the next line, so a
        # header without a trailing newline would glue them together
        # ("#!/bin/bashcd /path/..."), silently losing the cd into the job dir.
        if jobheader and not jobheader.endswith("\n"):
            jobheader = jobheader + "\n"
        self.jobheader = jobheader
        if calculator_command is None:
            try:
                calculator_command = self.interface.run_command()
            except NotImplementedError:
                calculator_command = None
        self.calculator_command = calculator_command
        # The jobscript writers append these strings verbatim; None (a stage
        # that does not need an environment) used to crash them with
        # "write() argument must be str, not None".
        self.environment_activate = environment_activate or ''
        self.environment_deactivate = environment_deactivate or ''
        self.parallel_over_configurations = parallel_over_configurations
        # Submit the generated run_all_*.sh scripts at the end of submit().
        # The pipeline sets AUTOMAG_AUTO_SUBMIT=0 (from "submit":
        # {"auto_submit": False}) to only write inputs.
        if auto_submit is None:
            flag = os.environ.get('AUTOMAG_AUTO_SUBMIT', '1').strip().lower()
            auto_submit = flag not in ('0', 'false', 'no', 'off')
        self.auto_submit = auto_submit

        # When the runner asks for a task manifest (AUTOMAG_TASK_MANIFEST), the
        # stage records every per-calculation job script instead of submitting
        # run_all_*.sh as a whole.  The runner then starts the individual jobs
        # (honouring max_parallel and priorities) and supervises them.
        self.manifest_path = os.environ.get('AUTOMAG_TASK_MANIFEST') or None
        #: directory of the MAE reference (``z``) job of the current run, used
        #: to make every spin-rotation job depend on it.
        self._mae_reference_dir = None
        #: reference directories created by this stage run (see _record_task)
        self._reference_dirs = set()

        self.write_charges_script_name = 'write_charges.py'
        self.write_charges_script_path = os.path.join(str(code_root()), f'common/{self.write_charges_script_name}')

        self.write_magmoms_script_name = 'write_magmoms_input.py'
        self.write_magmoms_script_path = os.path.join(str(code_root()), f'common/{self.write_magmoms_script_name}')

        self.write_output_script_name = 'write_output.py'
        self.write_output_script_path = os.path.join(str(code_root()), f'common/{self.write_output_script_name}')        

        # A jobscript runs under sh, where `source` is a special builtin: if the
        # environment script is missing the shell aborts the whole job instead
        # of carrying on, so nothing after the activation line runs (no
        # calculation, no result writer, no sentinel).  Guard the common conda
        # form with a file test.
        self.environment_activate = self._guard_activation(self.environment_activate)

    @staticmethod
    def _guard_activation(text):
        """Wrap a ``source <script>`` line in an existence test.

        A jobscript runs under ``sh``, where ``source`` is a special builtin: a
        missing file aborts the whole job, so every line after the activation
        (the calculation, the result writer, the sentinel) silently never runs.
        That is how a stale ``source .venv/bin/activate`` default used to break
        the prophet stages.
        """
        if not text or text.lstrip().startswith('if '):
            return text
        lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
        body = ' '.join(lines)
        tokens = body.split()
        if not tokens or tokens[0] != 'source' or len(tokens) < 2:
            return text
        path = tokens[1].strip('"\'')
        return f'if [ -e {path} ]; then {body}; fi'

    def submit(self):
        """Write all inputs and (unless ``auto_submit`` is False) submit them."""
        self._submit()
        self._flush_submissions()

    def _submit(self):
        params = copy(self.fix_params)
        if self.var_params:

            self.atoms = read(self.poscar_file)
            calcfold = os.path.join(str(data_root()), 'CalcFold')
            compound_dir = os.path.join(calcfold, f"{self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}")
            
            # creating compound_dir if it does not exist
            try:
                os.mkdir(compound_dir)
            except:
                pass

            calculator_dir = os.path.join(compound_dir, f'{self.calculator}')

            # creating calculator_dir if it does not exist
            try:
                os.mkdir(calculator_dir)
            except:
                pass


            convergence_dir = os.path.join(calculator_dir, 'convergence')

            # creating convergence_dir if it does not exist
            try:
                os.mkdir(convergence_dir)
            except:
                pass

            if self.mode == 'encut':
                self.conv_value_dir = os.path.join(convergence_dir, 'encut')
            elif self.mode == 'kgrid':
                self.conv_value_dir = os.path.join(convergence_dir, 'kgrid')
            try:
                os.mkdir(self.conv_value_dir)
            except:
                pass

            # write jobscript
            with open(f'{self.conv_value_dir}/jobscript','w') as f:
                f.write(self.jobheader)
                if '#SBATCH' in self.jobheader:
                    print(f"Using SLURM queue system for {self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.mode} convergence calculation")
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.mode}")
                    f.write("\n")

            for values in self.var_params:
                if len(values) == 1:
                    if self.mode == 'encut':

                        params['encut'] = values[0]
                    # else:
                    #     params['ldauu'] = [values[0], 0, 0]
                    #     params['ldauj'] = [values[0], 0, 0]
                    name = self.mode + str(values[0])
                elif len(values) == 2:
                    params['sigma'] = values[0]
                    params['kpts'] = values[1]
                    name = self.mode + str(values[0]) + '-' + str(values[1])
                else:
                    raise ValueError('Convergence tests for three parameters simultaneously are not supported.')

                self.write_input(params, name)

        else:
            if self.name is not None:
                self.write_input(params, f'{self.name}')
            else:
                self.write_input(params, self.mode)

    def write_input(self, params, name, rewrite=False):

        ### TODO: make a check if calculations folders are exist and calculations are finished successfully 

        # create an atoms object as a class atribute to make it accesible across the class methods and encode it

        # create working directory for manual submission
        if self.var_params:
            state_dir = os.path.join(self.conv_value_dir, f'{name}')
        else:
            self.atoms = read(self.poscar_file)
            calcfold = os.path.join(str(data_root()), 'CalcFold')
            compound_dir = os.path.join(calcfold, f"{self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}")
            state_dir = os.path.join(compound_dir, f'{self.calculator}/{name}')

        try:
            os.makedirs(state_dir, exist_ok=True)
        except:
            pass

        def create_mae_dir(state_dir):
            # directory with all MAE calculations
            U = np.round(float(params['ldauu'][next(i for i, x in enumerate(params['ldaul']) if x > 0)]),1)
            J = np.round(float(params['ldauj'][next(i for i, x in enumerate(params['ldaul']) if x > 0)]),1)
            encut = params['encut']
            kpts = params['kpts']
            mae_dir = os.path.join(state_dir, f'mae_U{U:.1f}_J{J:.1f}_K{fmt_kpts(kpts)}_EN{encut}{self.mae_tag}')
            try:
                os.mkdir(mae_dir)
            except:
                pass


            return mae_dir

        def write_collinear_reference(z_dir, params):
            """Write the collinear (ISPIN=2) SCF run that provides the reference
            CHGCAR/WAVECAR for all non-collinear MAE runs.

            MAE.py always starts the spin-rotation runs from the *collinear*
            density of the K/ENCUT convergence calculation (ICHARG=11,
            ISTART=1).  If the 2_coll stage did not keep CHGCAR/WAVECAR we have
            to recompute that reference here: starting the MAE runs from a
            self-consistent non-collinear density instead breaks the
            E(m) = E(-m) symmetry and biases the anisotropy energy.
            """
            coll_dir = os.path.join(z_dir, 'collinear', 'singlepoint')
            os.makedirs(coll_dir, exist_ok=True)

            coll_params = copy(params)
            coll_params.pop('saxis', None)
            # these tags live in the #_ncl_ section of MAE/INCAR and are not
            # present in the collinear run (VOSKOWN and GGA_COMPAT change the
            # energy, LORBIT only the output)
            coll_params.pop('voskown', None)
            coll_params.pop('gga_compat', None)
            coll_params.pop('lorbit', None)
            coll_params['lnoncollinear'] = False
            coll_params['lsorbit'] = False
            coll_params['icharg'] = 2
            coll_params['istart'] = 0
            coll_params['lcharg'] = True
            coll_params['lwave'] = True
            coll_params['ispin'] = 2

            # MAE/INCAR uses NBANDS = 58 for the collinear run and 116 for the
            # non-collinear ones; halving reproduces that relation.
            if coll_params.get('nbands'):
                coll_params['nbands'] = max(1, int(coll_params['nbands']) // 2)

            # collinear runs need scalar moments: use the magnitude of the
            # supplied non-collinear vectors
            magmoms = np.array(self.magmoms, dtype=float)
            if magmoms.ndim == 2:
                scalars = np.linalg.norm(magmoms, axis=1)
            else:
                scalars = magmoms
            # ASE cannot change the shape of an existing initial_magmoms array,
            # so drop it first (it may already hold the 3-component vectors)
            if 'initial_magmoms' in self.atoms.arrays:
                del self.atoms.arrays['initial_magmoms']
            self.atoms.set_initial_magnetic_moments(scalars)

            calc = Vasp(atoms=self.atoms, directory=coll_dir, **coll_params)
            calc.write_input(self.atoms)

        def check_z_dir():
            chgcar_found = False
            # checking the WAVECAR and CHGCAR in z_dir (z_done marks a reference
            # density that was produced successfully by this workflow)
            if os.path.isfile(f'{z_dir}/singlepoint/CHGCAR')==True and os.path.isfile(f'{z_dir}/singlepoint/WAVECAR')==True and os.path.isfile(f'{z_dir}/singlepoint/z_done')==True:
                if os.path.getsize(f'{z_dir}/singlepoint/CHGCAR')>0 and os.path.getsize(f'{z_dir}/singlepoint/WAVECAR')>0:
                    print(f"Collinear CHGCAR and WAVECAR are found in {z_dir}/singlepoint directory")
                    chgcar_found = True
            # checking the WAVECAR and CHGCAR in state_dir/recalc
            elif os.path.isfile(f'{state_dir}/recalc/CHGCAR')==True and os.path.isfile(f'{state_dir}/recalc/WAVECAR')==True:
                if os.path.getsize(f'{state_dir}/recalc/CHGCAR')>0 and os.path.getsize(f'{state_dir}/recalc/WAVECAR')>0:
                    print(f"Collinear CHGCAR and WAVECAR are found in {state_dir}/recalc directory")
                    os.makedirs(f'{z_dir}/singlepoint', exist_ok=True)
                    shutil.copytree(f'{state_dir}/recalc',
                                    f'{z_dir}/singlepoint', dirs_exist_ok=True)
                    # make the collinear k-point list available as KPOINTS for
                    # the ncl runs (VASP expands IBZKPT to the full mesh for ncl)
                    if os.path.isfile(f'{z_dir}/singlepoint/IBZKPT'):
                        shutil.copy2(f'{z_dir}/singlepoint/IBZKPT',
                                     f'{z_dir}/singlepoint/KPOINTS')
                    open(f'{z_dir}/singlepoint/z_done', 'w').close()
                    chgcar_found = True
            # checking the WAVECAR and CHGCAR in state_dir/singelpoint
            elif os.path.isfile(f'{state_dir}/singlepoint/CHGCAR')==True and os.path.isfile(f'{state_dir}/singlepoint/WAVECAR')==True:
                if os.path.getsize(f'{state_dir}/singlepoint/CHGCAR')>0 and os.path.getsize(f'{state_dir}/singlepoint/WAVECAR')>0:
                    print(f"Collinear CHGCAR and WAVECAR are found in {state_dir}/singlepoint directory")
                    os.makedirs(f'{z_dir}/singlepoint', exist_ok=True)
                    shutil.copytree(f'{state_dir}/singlepoint',
                                    f'{z_dir}/singlepoint', dirs_exist_ok=True)
                    # make the collinear k-point list available as KPOINTS for
                    # the ncl runs (VASP expands IBZKPT to the full mesh for ncl)
                    if os.path.isfile(f'{z_dir}/singlepoint/IBZKPT'):
                        shutil.copy2(f'{z_dir}/singlepoint/IBZKPT',
                                     f'{z_dir}/singlepoint/KPOINTS')
                    open(f'{z_dir}/singlepoint/z_done', 'w').close()
                    chgcar_found = True

            else:
                print(f"Collinear CHGCAR and/or WAVECAR are not found in {state_dir}/recalc nor in {state_dir}/singlepoint directory")
                chgcar_found = False
                try:
                    os.mkdir(z_dir)
                except:
                    pass


            if chgcar_found == False:
                # Recompute the collinear reference density, then run the
                # non-collinear reference starting from it (ICHARG=11,
                # ISTART=1), exactly as MAE.py does.
                write_collinear_reference(z_dir, params)
                params['lnoncollinear'] = True
                params['lsorbit'] = True
                params['icharg'] = 11
                params['istart'] = 1
                params['lcharg'] = True
                params['lwave'] = True
                params['saxis'] = [0.0, 0.0, 1.0]
                # writing input files
                self.write_vasp_input_files(z_dir,'singlepoint',params)
                # writing the two-step reference jobscript
                self._reference_dirs.add(os.path.abspath(z_dir))
                self.write_jobscript(jobdir=z_dir,
                                     jobscript_name='jobscript_mae_theta_phi',
                                     mode='mae_z',
                                     write_output=False,
                                     keep_large_files=True)

            return chgcar_found


        if self.mode == 'singlepoint':
            if name == 'nm':

                # write 
                self._write_inputs(state_dir, 'singlepoint', params)

                # write jobscript
                self.write_jobscript(jobdir=state_dir,mode='singlepoint')

            else:

                # single-point run + recalc run (VASP); other codes only need
                # the single-point run.
                self._write_inputs(state_dir, 'singlepoint+recalc', params)

                job_mode = ('singlepoint+recalc'
                            if self.interface.name == 'vasp'
                            else 'singlepoint')
                # write jobscript
                self.write_jobscript(jobdir=state_dir, mode=job_mode)


        elif self.mode == 'perturbations':
            self._require_capability('ldau')

            self.ch_symbols = self.atoms.get_chemical_symbols()
            self.atom_ucalc = self.ch_symbols[self.dummy_position]
            self.ch_symbols[self.dummy_position] = self.dummy_atom
            # state_dir_pert = os.path.join(state_dir, 'perturbations')
            state_dir_pert = state_dir
            self.atoms.set_chemical_symbols(self.ch_symbols)

            print(f' atom_ucalc = {self.atom_ucalc}')
            print(f' dummy_atom = {self.dummy_atom}')

            # resolving the path to VASP pseudos
            if self.calculator == "vasp":
                if 'xc' in params.keys():
                    if params['xc'] == 'PBE':
                        pp_path = os.path.join(os.environ.get('VASP_PP_PATH'), 'potpaw_PBE')
                    elif params['xc'] == 'LDA':
                        pp_path = os.path.join(os.environ.get('VASP_PP_PATH'), 'potpaw_LDA')
                else:
                    pp_path = os.path.join(os.environ.get('VASP_PP_PATH'), 'potpaw_PBE')

                # checking if the '_sv', '_pv', '_GW' or other version of PAW potential is used
                if 'setups' in params.keys():
                    if isinstance(params['setups'], dict):
                        if self.atom_ucalc in params['setups'].keys():
                            potpaw_name = self.atom_ucalc + params['setups'][self.atom_ucalc]
                        else:
                            potpaw_name = self.atom_ucalc
                    else:
                        potpaw_name = self.atom_ucalc
                else:
                    potpaw_name = self.atom_ucalc

                atom_ucalc_pp_path = os.path.join(pp_path, f'{potpaw_name}/POTCAR')
                dummy_atom_pp_path = os.path.join(pp_path, f'{self.dummy_atom}/POTCAR')

                dummy_atom_pp_path_temp = os.path.join(pp_path, f'{self.dummy_atom}/_POTCAR')

                print(f'atom_ucalc_pp_path = {atom_ucalc_pp_path}')
                print(f'dummy_atom_pp_path = {dummy_atom_pp_path}')

                # temporary renaming the dummy atom POTCAR
                shutil.move(dummy_atom_pp_path, dummy_atom_pp_path_temp)
                # copying the ucalc atom POTCAR to the dummy atom folder
                shutil.copy2(atom_ucalc_pp_path, dummy_atom_pp_path)




            # write files for common singlepoint calculation for WAVECAR and CHGCAR
            self.write_vasp_input_files(state_dir_pert,'singlepoint',params)

            # write the jobscript
            self.write_jobscript(jobdir=state_dir_pert,
                                 params=params,mode=self.mode)

            # restoring the name of the dummy atom POTCAR
            shutil.move(dummy_atom_pp_path_temp, dummy_atom_pp_path)


        elif self.mode == 'encut' or self.mode == 'kgrid':

                # write input files
                self._write_inputs(state_dir, 'singlepoint', params)

                # write the jobscript
                self.write_jobscript(jobdir=state_dir,mode=self.mode)


        elif self.mode == 'mae_theta_phi':
            self._require_capability('noncollinear')

            ### Finding SAXIS that correspond to the lowest and highest energy

            mae_dir = create_mae_dir(state_dir)

            # Regenerate the jobscript from scratch: with
            # parallel_over_configurations=False every write_jobscript() call
            # appends to the same file, so re-running the submission would
            # otherwise duplicate every calculation.
            mae_jobscript = os.path.join(mae_dir, 'jobscript_mae_theta_phi')
            if os.path.isfile(mae_jobscript):
                os.remove(mae_jobscript)

            # directory with collinear calculation with SAXIS || z
            z_dir = os.path.join(mae_dir, 'z')
            try:
                os.mkdir(z_dir)
            except:
                pass


            if self.calculator == "vasp":
                chgcar_found = check_z_dir()




            phi = np.linspace(0.0001, 2 * np.pi-0.0001, self.Nph+1)
            theta = np.linspace(0+0.0001, np.pi-0.00001, self.Nth+1)
            THETA, PHI = np.meshgrid(theta, phi)

            # ncl_magmom = np.array([(0,0,m) for m in list(self.magmoms)])
            # self.magmoms = ncl_magmom

            params['voskown'] = 1
            params['lnoncollinear'] = True
            params['lsorbit'] = True
            params['icharg'] = 11
            params['istart'] = 1
            params['gga_compat'] = False
            params['lcharg'] = False
            params['lwave'] = False
            # params['magmom'] = ncl_magmom
            # self.set_magmoms(params)
            # self.atoms.set_initial_magnetic_moments(ncl_magmom)


            for phin, thetan in zip(PHI.flatten(),THETA.flatten()):
                # creating folder for calculation at fixed Phi and Theta
                phin_thetan_dir_name = 'PhTh_'+str(np.round((phin/np.pi)*180,2))+'_'+str(np.round((thetan/np.pi)*180,2))
                phin_thetan_dir = os.path.join(mae_dir, phin_thetan_dir_name)
                try:
                    os.mkdir(phin_thetan_dir)
                except:
                    pass

                X,Y,Z = RotatingAngles(thetan, phin)
                params['saxis'] = [np.round(X,3),np.round(Y,3),np.round(Z,3)]

                # write input files
                if self.calculator == "vasp":
                    # only single-point run
                    self.write_vasp_input_files(phin_thetan_dir,'singlepoint',params)

                # jobdir = phin_thetan_dir

                calcname = f'_MAE_{phin_thetan_dir_name}'

                self.write_jobscript(jobdir=phin_thetan_dir,
                                     jobdir_prev=f'{z_dir}/singlepoint',
                                     jobscript_name='jobscript_mae_theta_phi',
                                     calcname=f'_MAE_{phin_thetan_dir_name}',
                                     mode='nsc',write_output=False,keep_large_files=False)


        elif self.mode == 'mae_curve':
            self._require_capability('noncollinear')

            mae_dir = create_mae_dir(state_dir)

            # regenerate the jobscript from scratch (see mae_theta_phi above)
            mae_jobscript = os.path.join(mae_dir, 'jobscript_mae_curve')
            if os.path.isfile(mae_jobscript):
                os.remove(mae_jobscript)

            # directory with collinear calculation with SAXIS || z
            z_dir = os.path.join(mae_dir, 'z')
            try:
                os.mkdir(z_dir)
            except:
                pass

            N_MAE = self.N_MAE
            MAE_x = self.MAE_x
            MAE_z = self.MAE_z
            MAE_y = self.MAE_y

            params['voskown'] = 1
            params['lnoncollinear'] = True
            params['lsorbit'] = True
            params['icharg'] = 11
            params['istart'] = 1
            params['gga_compat'] = False
            params['lcharg'] = False
            params['lwave'] = False

            if self.calculator == "vasp":
                chgcar_found = check_z_dir()

                # E_ref_MAE = float((Oszicar(f"{z_dir}/singlepoint/OSZICAR").all_energies[-1])[-2])

            for alpha in  np.linspace(0, 2*np.pi, N_MAE+1):
                alpha_dir_name = 'K_'+fmt_kpts(params['kpts'])+'_RtMAE_'+str(np.round((alpha/np.pi)*180,2))
                alpha_dir = os.path.join(mae_dir, alpha_dir_name)
                try:
                    os.mkdir(alpha_dir)
                except:
                    pass

                SAX = np.sin(alpha)*MAE_y+np.cos(alpha)*MAE_x
                # searchExp = 'SAXIS'
                print('alpha: ', np.round(alpha*180/np.pi,3), ', SAXIS: ', np.round(SAX,3))
                params['saxis'] = np.round(SAX,3).tolist()

                # write input files
                if self.calculator == "vasp":
                    # only single-point run
                    self.write_vasp_input_files(alpha_dir,'singlepoint',params)

                # jobdir = phin_thetan_dir

                calcname = f'_MAE_{alpha_dir_name}'

                self.write_jobscript(jobdir=alpha_dir,
                                     jobdir_prev=f'{z_dir}/singlepoint',
                                     jobscript_name='jobscript_mae_curve',
                                     calcname=f'_MAE_curve_{alpha_dir_name}',
                                     mode='nsc',write_output=False,keep_large_files=False)

        elif self.mode == 'relax':
            self._write_inputs(state_dir, 'singlepoint', params)
            self.write_jobscript(jobdir=state_dir, mode='singlepoint',
                                 write_output=False, keep_large_files=True)

        else:
            pass

    def _require_capability(self, capability):
        """Raise a clear error if the active calculator lacks ``capability``."""
        if not getattr(self.interface, f'supports_{capability}', False):
            raise NotImplementedError(
                f"Mode '{self.mode}' requires the '{capability}' capability, "
                f"which calculator '{self.calculator}' does not provide."
            )

    def _write_inputs(self, state_dir, innermode, params):
        """Write calculator inputs through the active interface.

        VASP keeps using the long-standing ``write_vasp_input_files`` code
        path (including its LDA+U / non-collinear handling).  Any other
        calculator is driven purely through its interface, so new codes can be
        added without touching this class.
        """
        if self.interface.name == 'vasp':
            self.write_vasp_input_files(state_dir, innermode, params)
            return

        # Non-VASP codes do not have a separate "recalc with final moments"
        # step; a single self-consistent run is enough.
        workdir = os.path.join(state_dir, 'singlepoint')
        os.makedirs(workdir, exist_ok=True)
        # Set the initial moments on the Atoms object itself; VASP-specific
        # tags (ISPIN, LORBIT) are not added for other codes.
        magmoms = np.array(self.magmoms)
        if magmoms.any():
            if 'initial_magmoms' in self.atoms.arrays:
                del self.atoms.arrays['initial_magmoms']
            self.atoms.set_initial_magnetic_moments(magmoms)
        self.interface.write_input(self.atoms, workdir, dict(params))
        self.write_initial_magmoms(os.path.join(workdir, 'initial_magmoms.txt'))

    def set_magmoms(self,params):

        if self.magmoms.any() == 'previous':
            # assert 'encode' not in self
            magmoms = self.atoms.get_magnetic_moments().round()
        else:
            magmoms = np.array(self.magmoms)

        if self.magmoms.any():
            # add the necessary VASP parameters
            params['lorbit'] = 11
            params['ispin'] = 2
            # ASE cannot change the shape of an existing initial_magmoms array
            # (scalar for collinear vs 3-component for non-collinear runs)
            if 'initial_magmoms' in self.atoms.arrays:
                del self.atoms.arrays['initial_magmoms']
            self.atoms.set_initial_magnetic_moments(magmoms)

        return params


    def write_vasp_input_files(self,state_dir,innermode='singlepoint',params = None, pert_value = None):

        # if magmoms in input
        if 'magmoms' in self.__dict__.keys():
            # if self.magmoms != None:
            # self.set_magmoms()
            params = self.set_magmoms(params)


        if innermode == 'singlepoint' or innermode == 'recalc':
            workdir =  os.path.join(state_dir, innermode)

            try:
                os.mkdir(workdir)
            except:
                pass

            # creating ase.calculator object and writing input   
            calc = Vasp(atoms=self.atoms,
                        directory=workdir,
                        **params)

            calc.write_input(self.atoms)

            # create input script
            if innermode == 'singlepoint':

                if self.mode == 'singlepoint':
                    self.write_initial_magmoms(f'{workdir}/initial_magmoms.txt')

        elif innermode == 'singlepoint+recalc':

            workdir_singlepoint =  os.path.join(state_dir, 'singlepoint')
            workdir_recalc =  os.path.join(state_dir, 'recalc')

            try:
                os.mkdir(workdir_singlepoint)
                os.mkdir(workdir_recalc)
            except:
                pass


            # creating ase.calculator object for singlepoint run and writing input   
            calc_singlepoint = Vasp(atoms=self.atoms,
                        directory=workdir_singlepoint,
                        **params)

            calc_singlepoint.write_input(self.atoms)

            # creating ase.calculator object for recalc run and writing input   
            calc_recalc = Vasp(atoms=self.atoms,
                        directory=workdir_recalc,
                        **params)

            calc_recalc.write_input(self.atoms)

            self.write_initial_magmoms(f'{workdir_singlepoint}/initial_magmoms.txt')


        elif innermode == 'nsc' or innermode == 'sc':

            workdir =  os.path.join(state_dir, innermode)

            try:
                os.mkdir(workdir)
            except:
                pass

            atom_ucalc = Element(self.atom_ucalc)
            elem_list_sorted, indices = np.unique(self.atoms.get_chemical_symbols(), return_index=True)
            elem_list = elem_list_sorted[np.argsort(indices)]

            params['ldaul'] = []
            params['ldauu'] = []
            params['ldauj'] = []
            for atom in elem_list:
                if atom == self.dummy_atom:
                    if atom_ucalc.is_transition_metal:
                        params['ldaul'].append(2)
                    elif atom_ucalc.is_lanthanoid or atom_ucalc.is_actinoid:
                        params['ldaul'].append(3)
                    else:
                        raise ValueError(f"Cannot calculate U for the element {self.atom_ucalc}")

                    params['ldauu'].append(pert_value)
                    params['ldauj'].append(pert_value)
                else:
                    params['ldaul'].append(-1)
                    params['ldauu'].append(0)
                    params['ldauj'].append(0)

            params['ldau'] = True
            params['ldautype'] = 3

            if innermode == 'nsc':
                params['icharg'] = 11
            elif  innermode == 'sc':
                params['icharg'] = 0

            # creating ase.calculator object and writing input   
            calc = Vasp(atoms=self.atoms,
                        directory=workdir,
                        **params)

            os.makedirs(workdir, exist_ok=True)
            calc.write_input(self.atoms)

        return



    def write_initial_magmoms(self,path_to_file):

        with open(path_to_file,'w') as f:
            for magmom in self.magmoms:
                f.write(f'{magmom} ')

        return

    def _write_result_writer(self, f, quantity, calc_mode):
        """Append the post-run output writer to a job script.

        VASP keeps using the bundled ``write_output.py``; other calculators can
        provide their own writer through ``CalculatorInterface.result_writer``.
        """
        if self.calculator == 'vasp':
            path = self.write_output_script_path
            # write_output.py reads sys.argv[4] unconditionally, so an
            # empty structure suffix must still be passed as a token.
            args = f'{quantity} vasp {calc_mode} "{self.struct_suffix}"'
            script = os.path.basename(path)
            copy_to_jobdir = not frozen()
        else:
            writer = self.interface.result_writer()
            if writer is None:
                return
            path, args = writer
            if args is None:
                args = f'{self.calculator} {calc_mode} {self.struct_suffix}'
            # Run the generic writer in place: it adds the automag checkout to
            # sys.path itself, so it does not need to be copied into the job
            # directory (and the surrounding package stays importable).
            script = path
            copy_to_jobdir = False
        f.write(self.environment_activate)
        f.write('\n')
        if copy_to_jobdir:
            f.write(f'cp {shlex.quote(str(path))} .\n')
            f.write(f'python {script} {args}\n')
        else:
            relative = os.path.relpath(str(path), str(code_root()))
            f.write(f'{helper_command(relative, args)}\n')
        f.write('\n')
        f.write(self.environment_deactivate)
        f.write('\n')


    def write_jobscript(self,jobdir,jobdir_prev=None,jobscript_name='jobscript',calcname='',params=None,mode='singlepoint',write_output=True,keep_large_files=False):

        """

        jobdir : directory for job
        jobdir_prev : directory with previous job 
        calcaname : name of calculation
        
        """

        # taking a higher level path to the jobdir
        job_top_dir = os.path.dirname(jobdir)
        # job_top_dir = os.path.dirname(os.path.dirname(jobdir))


        # writing a jobscript for singlepoint run (used in 2_coll stage)
        if mode == 'singlepoint' or mode == 'singlepoint+recalc':

            if self.parallel_over_configurations:
                # writing separate jobscripts for every configuration
                f = open(f'{jobdir}/{jobscript_name}','w')
                f.write(self.jobheader)
                if '#SBATCH' in self.jobheader:
                    print(f"Using SLURM queue system for {self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name} calculation")
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name}")   



            else:
                # writing one jobscript for all configurations
                if os.path.exists(f'{job_top_dir}/{jobscript_name}'):
                    # open existing jobscript file for appending lines
                    f = open(f'{job_top_dir}/{jobscript_name}','a')
                else:
                    # create new jobscript file and writing header
                    f = open(f'{job_top_dir}/{jobscript_name}','w')
                    f.write(self.jobheader)
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{mode}")  

            f.write('\n')
            f.write('\n')
            f.write(_cd_line(jobdir, 'singlepoint'))
            f.write('\n')
            f.write(self.calculator_command)
            f.write('\n')
            if not keep_large_files and self.interface.name == 'vasp':
                f.write(f'rm WAVECAR CHG\n') # remove large files

            if mode == 'singlepoint+recalc':
                # do recalculation with final magnetic moments
                f.write(_cd_line(jobdir, 'recalc'))
                f.write('\n')
                if frozen():
                    f.write(f'{helper_command("common/write_magmoms_input.py", "vasp")}\n')
                else:
                    f.write(f'cp {shlex.quote(str(self.write_magmoms_script_path))} .\n')
                    f.write(self.environment_activate)
                    f.write('\n')
                    if self.calculator == "vasp":
                        f.write(f'python {self.write_magmoms_script_name} vasp\n')
                f.write('\n')
                f.write(self.environment_deactivate)
                f.write('\n')
                f.write(self.calculator_command)
                f.write('\n')
            if not keep_large_files and self.interface.name == 'vasp':
                f.write(f'rm WAVECAR CHG\n') # remove large files

            if write_output:
                self._write_result_writer(f, quantity='magmoms', calc_mode='None')

            f.write('\n')
            f.write('\n')
            f.close()

        elif mode == 'perturbations':

            # start writing common jobscript for singlepoint calculation and calculations for all perturbations
            with open(f'{job_top_dir}/{jobscript_name}','w') as f:
                f.write(self.jobheader)
                if '#SBATCH' in self.jobheader:
                    print(f"Using SLURM queue system for {self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{mode}_{self.name} calculations")
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{mode}_{self.name}")
                f.write('\n')
                f.write('\n')
                f.write(_cd_line(jobdir, 'singlepoint'))
                f.write('\n')
                f.write(self.calculator_command)
                f.write('\n')

            # write files for perturbation calculations at different pert values
            for perturbation in self.pert_values:
                print(f'perturbation: {perturbation}')
                pert_dir = os.path.join(jobdir, f'{perturbation}')

                self.write_vasp_input_files(pert_dir,'nsc',params,pert_value=perturbation)
                self.write_vasp_input_files(pert_dir,'sc',params,pert_value=perturbation)

                # appending the part to the jobscript
                with open(f'{job_top_dir}/{jobscript_name}','a') as f:
                    f.write('\n')
                    f.write(_cd_line(pert_dir, 'nsc'))
                    f.write(f'cp ../../singlepoint/WAVECAR . \n')
                    f.write(f'cp ../../singlepoint/CHGCAR . \n')
                    f.write('\n')
                    f.write(self.calculator_command)
                    f.write('\n')
                    f.write(_cd_line(pert_dir, 'sc'))
                    f.write(f'cp ../../singlepoint/WAVECAR . \n')
                    f.write('\n')
                    f.write(self.calculator_command)
                    f.write('\n')

            if write_output:
            # os.system(f'cp {self.write_charges_script_path} {state_dir_pert}')
                with open(f'{job_top_dir}/{jobscript_name}','a') as f:
                    f.write(_cd_line(job_top_dir))
                    if frozen():
                        f.write(f'{helper_command("common/write_charges.py", f"{self.dummy_position} {self.calculator}")}\n')
                    else:
                        f.write(f'cp {shlex.quote(str(self.write_charges_script_path))} .\n')
                        f.write(self.environment_activate)
                        f.write('\n')
                        # if self.calculator == "vasp":
                        f.write(f'python {self.write_charges_script_name} {self.dummy_position} {self.calculator}\n')
                    f.write('\n')
                    f.write(self.environment_deactivate)            
                    f.write('\n')

        elif mode == 'encut' or mode == 'kgrid':
            # add the lines to the jobscript
            with open(f'{self.conv_value_dir}/{jobscript_name}','a') as f:
                f.write(_cd_line(jobdir, 'singlepoint'))
                f.write(self.calculator_command)
                f.write('\n')
                if self.interface.name == 'vasp':
                    f.write(f'rm WAVECAR CHG\n') # remove large files
                if write_output:
                    self._write_result_writer(f, quantity='energy', calc_mode=self.mode)
                f.write('\n')            

            # The script above accumulates every convergence point, so it can
            # only be submitted as a whole.  The pipeline starts and tracks one
            # calculation at a time, so give every point its own jobscript.
            with open(os.path.join(jobdir, 'jobscript'), 'w') as own:
                own.write(self.jobheader)
                own.write(f'cd {jobdir}/singlepoint\n')
                own.write(self.calculator_command + '\n')
                if self.interface.name == 'vasp':
                    own.write('rm WAVECAR CHG\n')
                if write_output:
                    own.write(self._result_writer_text(quantity='energy',
                                                       calc_mode=self.mode))
                own.write('\n')

        elif mode == 'nsc':

            # write jobscript
            if self.parallel_over_configurations:
                # writing separate jobscripts for every configuration
                f = open(f'{jobdir}/{jobscript_name}','w')
                f.write(self.jobheader)
                if '#SBATCH' in self.jobheader:
                    print(f"Using SLURM queue system for {self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name}{calcname} MAE calculation")
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name}{calcname}")                    
            else:
                # writing one jobscript for all configurations
                if os.path.exists(f'{job_top_dir}/{jobscript_name}'):
                    # open existing jobscript file for appending lines
                    f = open(f'{job_top_dir}/{jobscript_name}','a')
                else:
                    # create new jobscript file and writing header
                    f = open(f'{job_top_dir}/{jobscript_name}','w')
                    f.write(self.jobheader)
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_MAE")  

            f.write('\n')
            f.write('\n')
            f.write(_cd_line(jobdir, 'singlepoint'))
            f.write('\n')
            # the reference (z) calculation may still be running when this job
            # starts (e.g. when every job is submitted at once), so wait for it
            f.write(f'while [ ! -f {jobdir_prev}/z_done ]; do sleep 30; done\n')
            # use the same k-point list as the reference calculation (see mae_z).
            # NB: z/singlepoint/KPOINTS is the collinear IBZKPT copied by mae_z;
            # do NOT use z/singlepoint/IBZKPT here - for a non-collinear run VASP
            # rewrites IBZKPT with the expanded full mesh (512 instead of 260),
            # which is incompatible with the reference energy and WAVECAR.
            f.write(f'cp {shlex.quote(str(jobdir_prev) + "/KPOINTS")} ./KPOINTS \n')
            f.write(f'cp {shlex.quote(str(jobdir_prev) + "/CHGCAR")} ./CHGCAR \n')
            f.write(f'rm -f WAVECAR \n')
            f.write(f'ln -s {jobdir_prev}/WAVECAR ./WAVECAR \n')
            f.write('\n')
            f.write(self.calculator_command)
            f.write('\n')
            if not keep_large_files:
                f.write(f'rm WAVECAR CHG\n') # remove large files
            f.write('\n')
            f.write('\n')
            f.write('\n')
            f.close()



        elif mode == 'mae_z':
            # two-step reference calculation:
            #   1. collinear SCF run that writes CHGCAR/WAVECAR
            #   2. non-collinear run starting from that density (ICHARG=11)
            # The spin-rotation runs then start from step 2, like in MAE.py.
            if self.parallel_over_configurations:
                # writing separate jobscripts for every configuration
                f = open(f'{jobdir}/{jobscript_name}','w')
                f.write(self.jobheader)
                if '#SBATCH' in self.jobheader:
                    print(f"Using SLURM queue system for {self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name}{calcname} MAE reference calculation")
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_{self.name}{calcname}")
            else:
                # writing one jobscript for all configurations
                if os.path.exists(f'{job_top_dir}/{jobscript_name}'):
                    # open existing jobscript file for appending lines
                    f = open(f'{job_top_dir}/{jobscript_name}','a')
                else:
                    # create new jobscript file and writing header
                    f = open(f'{job_top_dir}/{jobscript_name}','w')
                    f.write(self.jobheader)
                    f.write(f"#SBATCH --job-name={self.atoms.get_chemical_formula(mode='metal')}{self.struct_suffix}_MAE")

            f.write('\n')
            f.write('\n')
            f.write(f'rm -f {shlex.quote(str(jobdir) + "/singlepoint/z_done")}\n')
            f.write(_cd_line(jobdir, 'collinear', 'singlepoint'))
            f.write('\n')
            f.write(self.calculator_command)
            f.write('\n')
            f.write('\n')
            f.write(_cd_line(jobdir, 'singlepoint'))
            # Use the collinear k-point list (IBZKPT) for the non-collinear
            # runs, exactly as MAE.py does.  The collinear run exploits
            # time-reversal symmetry (half of the mesh), while a
            # non-collinear/SOC run cannot, so a freshly generated mesh would
            # be incompatible with the WAVECAR and VASP would abort with
            # "LAPACK: Routine ZPOTRF failed".
            f.write(f'cp ../collinear/singlepoint/IBZKPT ./KPOINTS \n')
            f.write(f'cp ../collinear/singlepoint/CHGCAR ./CHGCAR \n')
            f.write(f'cp ../collinear/singlepoint/WAVECAR ./WAVECAR \n')
            f.write('\n')
            f.write(self.calculator_command)
            f.write('\n')
            f.write(f'touch {jobdir}/singlepoint/z_done\n')
            f.write('\n')
            f.write('\n')
            f.close()

        # write helping script for submitting the calculations through the job system
        if self.parallel_over_configurations:
            # appending a line to the submit script
            # the reference (mae_z) job belongs to the same submit script as the
            # spin-rotation (nsc) jobs, and is appended first
            submit_mode = 'nsc' if mode == 'mae_z' else mode
            script_name = f'{job_top_dir}/run_all_{submit_mode}.sh'
            if not os.path.exists(script_name):
                with open(script_name,'w') as f1:
                    f1.write('#!/bin/sh\n')
                try:
                    os.chmod(script_name, 0o755)
                except OSError:
                    pass
            if '#SBATCH' in self.jobheader:
                # using slurm scheduler
                exec_command = 'sbatch' 
            elif '#PBS' in self.jobheader:
                # using pbs scheduler
                exec_command = 'qsub'
            else:
                # no scheduler: run the job script with the pipeline's shell
                exec_command = script_launcher()

            submit_command = (f'cd {shlex.quote(str(jobdir))}; '
                              f'{exec_command} {shlex.quote(jobscript_name)}\n')
            self._queue_submission(script_name, submit_command)
            # convergence points have their own jobscript (see above)
            record_name = ('jobscript' if mode in ('encut', 'kgrid')
                           else jobscript_name)
            self._record_task(jobdir, record_name, mode,
                              jobdir_prev=jobdir_prev)

        return

    # ------------------------------------------------------------------
    # Task manifest (read by the pipeline runner)
    # ------------------------------------------------------------------
    def _result_writer_text(self, quantity, calc_mode):
        """The result-writer lines of one calculation, as a string."""
        import io

        buffer = io.StringIO()
        self._write_result_writer(buffer, quantity=quantity,
                                  calc_mode=calc_mode)
        return buffer.getvalue()

    def _record_task(self, jobdir, jobscript_name, mode, jobdir_prev=None):
        """Record one per-calculation job script in the task manifest.

        The runner starts these jobs itself: one job per calculation, at most
        ``max_parallel`` at a time, and it knows from the manifest which job
        has to finish before another one may start (the 4_mae reference
        calculation precedes the angle grid).
        """
        if not self.manifest_path:
            return
        jobdir = os.path.abspath(jobdir)
        jobscript = os.path.join(jobdir, jobscript_name)
        if not os.path.isfile(jobscript):
            return
        # A sentinel written by the job itself is the most reliable "this
        # calculation is finished" marker for every calculator.
        sentinel = os.path.join(jobdir, '.automag_done')
        with open(jobscript, 'a') as handle:
            handle.write(f'touch {shlex.quote(sentinel)}\n')
        entry = {
            'jobdir': jobdir,
            'jobscript': jobscript_name,
            'launcher': 'auto',
            'mode': mode,
            'kind': 'reference' if mode == 'mae_z' else 'calculation',
            'depends_on': self._dependency_dir(jobdir_prev),
            # The result markers of this calculator: OUTCAR for VASP, results.json
            # for prophet_spin, ...  (see CalculatorInterface.result_markers).
            'done': self._result_markers(jobdir, sentinel),
        }
        with open(self.manifest_path, 'a') as handle:
            handle.write(json.dumps(entry) + '\n')

    def _result_markers(self, jobdir, sentinel):
        """Markers proving that one calculation finished (for the runner)."""
        markers = [{'kind': 'file', 'path': sentinel}]
        producer = getattr(self.interface, 'result_markers', None)
        if producer is not None:
            markers += [dict(spec) for spec in producer(jobdir)]
        else:
            markers.append({'kind': 'outcar',
                            'path': os.path.join(jobdir, 'singlepoint',
                                                 'OUTCAR')})
        return markers

    def _dependency_dir(self, jobdir_prev):
        """Job directory a spin-rotation calculation depends on (or None)."""
        if not jobdir_prev:
            return None
        candidate = os.path.abspath(str(jobdir_prev).rstrip('/'))
        if os.path.basename(candidate) == 'singlepoint':
            candidate = os.path.dirname(candidate)
        return candidate if candidate in self._reference_dirs else None

    # ------------------------------------------------------------------
    # Job submission
    # ------------------------------------------------------------------
    def _queue_submission(self, script_name, submit_command):
        """Append a submit command to a ``run_all_*.sh`` script.

        The script is recreated (truncated) the first time this process touches
        it, so commands left over from an earlier run are never resubmitted.
        """
        if script_name not in _SUBMIT_BUFFERS:
            with open(script_name, 'w') as handle:
                handle.write('#!/bin/sh\n')
            try:
                os.chmod(script_name, 0o755)
            except OSError:
                pass
            _SUBMIT_BUFFERS[script_name] = []
        _SUBMIT_BUFFERS[script_name].append(submit_command)
        with open(script_name, 'a') as handle:
            handle.write(submit_command)

    def _flush_submissions(self):
        """Launch the commands queued since the last flush."""
        for script_name, commands in list(_SUBMIT_BUFFERS.items()):
            done = _SUBMITTED_COUNTS.get(script_name, 0)
            pending = commands[done:]
            if not pending:
                continue
            _SUBMITTED_COUNTS[script_name] = len(commands)
            if not self.auto_submit:
                print(f'Inputs written; not submitting {script_name} '
                      '(auto_submit = False).')
                continue
            # Submit only the new commands: the script itself accumulates all
            # of them so that it can also be re-run by hand.
            directory = os.path.dirname(script_name) or '.'
            pending_script = os.path.join(
                directory, 'submit_pending_' + os.path.basename(script_name))
            with open(pending_script, 'w') as handle:
                handle.write('#!/bin/sh\n')
                handle.writelines(pending)
            print(f'Submitting {len(pending)} calculation(s): {script_name}')
            try:
                # ``sh`` does not exist in cmd.exe: script_argv() picks bash
                # on Windows and plain ``sh`` everywhere else.
                result = subprocess.run(
                    script_argv(os.path.basename(pending_script)),
                    cwd=directory)
            finally:
                try:
                    os.remove(pending_script)
                except OSError:
                    pass
            if result.returncode != 0:
                raise RuntimeError(
                    f'Submission of {script_name} failed with code '
                    f'{result.returncode}. Check the scheduler output.')

        if not _SUBMIT_BUFFERS and self.parallel_over_configurations is False:
            print('WARNING: parallel_over_configurations = False, so no job '
                  'was submitted. Submit the per-state job scripts manually or '
                  'set it to True.')


def write_submit_script(script_name,submit_command):

    with open(script_name,'a') as f:
        f.write(submit_command)


""" MAE functions """

def RotatingAngles(mytheta, myphi):
    x= np.sin(mytheta)*np.cos(myphi)
    y= np.sin(mytheta)*np.sin(myphi)
    z= np.cos(mytheta)
    return x,y,z