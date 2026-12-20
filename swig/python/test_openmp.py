"""Pass only if the expected-faster run beats the baseline by at least 20%."""
from importlib import simple
import statistics
import time
import os

import pytest

import phreeqcrm
import numpy as np


MIN_SPEEDUP = 0.20  # candidate must take <= 80% of baseline time
REPEATS = 30        # more repeats -> less noise
WARMUP = 2          # untimed runs to warm caches / imports / JIT

NXYZ = 200          # number of cells in the simulation
NSTEPS  = 200       # number of time steps in the simulation

def simple_advect(nthreads=1):

    nxyz = NXYZ
    phreeqc_rm = phreeqcrm.PhreeqcRM(nxyz, nthreads)
    phreeqc_rm.SetScreenOn(False)

    # Set properties
    status = phreeqc_rm.SetComponentH2O(False)
    phreeqc_rm.UseSolutionDensityVolume(False)

    # Open files
    status = phreeqc_rm.SetFilePrefix("simple_advect")
    phreeqc_rm.OpenFiles()

    # Set concentration units
    status = phreeqc_rm.SetUnitsSolution(2)           # 1, mg/L; 2, mol/L; 3, kg/kgs
    status = phreeqc_rm.SetUnitsExchange(1)           # 0, mol/L cell; 1, mol/L water; 2 mol/L rock

    # Set conversion from seconds to user units (days)
    time_conversion = 1.0 / 86400
    status = phreeqc_rm.SetTimeConversion(time_conversion)

    # Set initial porosity
    #por = [0.2] * nxyz
    por = np.full((nxyz), 0.2)
    status = phreeqc_rm.SetPorosity(por)

    # Set cells to print chemistry when print chemistry is turned on
    #print_chemistry_mask = [1] * nxyz
    print_chemistry_mask = np.full((nxyz), 1)
    status = phreeqc_rm.SetPrintChemistryMask(print_chemistry_mask)
    nchem = phreeqc_rm.GetChemistryCellCount()

    # --------------------------------------------------------------------------
    # Set initial conditions
    # --------------------------------------------------------------------------

    # Set printing of chemistry file
    status = phreeqc_rm.SetPrintChemistryOn(False, True, False)  # workers, initial_phreeqc, utility

    # Load database
    status = phreeqc_rm.LoadDatabase("phreeqc.dat")

    # Run file to define solutions and reactants for initial conditions, selected output
    status = phreeqc_rm.RunFile(True, True, True, "advect.pqi")
    # print("RunFile status: {}".format(status))

    # Clear contents of workers and utility
    input = "DELETE; -all"
    status = phreeqc_rm.RunString(True, False, True, input)
    # print("RunString status: {}".format(status))

    # Determine number of components to transport
    ncomps = phreeqc_rm.FindComponents()
    # print("FindComponents")

    # Get component information (as a tuple)
    components = phreeqc_rm.GetComponents()
    # print("GetComponents")
    # print("Components: {}".format(components))

    # for comp in components:
    #     phreeqc_rm.OutputMessage(comp)
    # phreeqc_rm.OutputMessage("\n")

    # Set array of initial conditions
    ic1 = [-1] * nxyz * 7
    for i in range(nxyz):
        ic1[i]            =  1  # Solution 1
        ic1[nxyz + i]     = -1  # Equilibrium phases none
        ic1[2 * nxyz + i] =  1  # Exchange 1
        ic1[3 * nxyz + i] = -1  # Surface none
        ic1[4 * nxyz + i] = -1  # Gas phase none
        ic1[5 * nxyz + i] = -1  # Solid solutions none
        ic1[6 * nxyz + i] = -1  # Kinetics none
    status = phreeqc_rm.InitialPhreeqc2Module(ic1)

    # Initial equilibration of cells
    time = 0.0
    time_step = 0.0
    status = phreeqc_rm.SetTime(time)
    status = phreeqc_rm.SetTimeStep(time_step)
    status = phreeqc_rm.RunCells()

    # for now use std::vector<double> wrapper for [inout] arrays
    #c_dbl_vect = phreeqcrm.DoubleVector(nxyz * len(components), 0.0)
    #status = phreeqc_rm.GetConcentrations(c_dbl_vect)
    c_dbl_vect = phreeqc_rm.GetConcentrations()

    # --------------------------------------------------------------------------
    # Set boundary condition
    # --------------------------------------------------------------------------

    # for now use std::vector<double> wrapper for [inout] arrays
    #bc_conc_dbl_vect = phreeqcrm.DoubleVector()
    nbound = 1
    #bc1 = [0] * nbound                            # solution 0 from Initial IPhreeqc instance
    bc1 = np.full((1), 0)
    #status = phreeqc_rm.InitialPhreeqc2Concentrations(bc_conc_dbl_vect, bc1)
    bc_conc_dbl_vect = phreeqc_rm.InitialPhreeqc2Concentrations(bc1)

    # --------------------------------------------------------------------------
    # Transient loop
    # --------------------------------------------------------------------------
    status = phreeqc_rm.SetTemperature([20.0] * nxyz)
    status = phreeqc_rm.SetPressure([2.0] * nxyz)

    time_step = 86400.0
    status = phreeqc_rm.SetTimeStep(time_step)

    nsteps = NSTEPS
    # phreeqc_rm.SetScreenOn(True)
    for steps in range(nsteps):
        # Transport calculation here

        message = 'Beginning transport calculation              {} days\n'.format(phreeqc_rm.GetTime() * phreeqc_rm.GetTimeConversion())
        phreeqc_rm.LogMessage(message)
        phreeqc_rm.ScreenMessage(message)
        
        message = '          Time step                          {} days\n'.format(phreeqc_rm.GetTimeStep() * phreeqc_rm.GetTimeConversion())
        phreeqc_rm.LogMessage(message)
        phreeqc_rm.ScreenMessage(message)

        simple_advection(c_dbl_vect, bc_conc_dbl_vect, ncomps, nxyz, nbound)

        # Transfer data to PhreeqcRM for reactions
        print_selected_output_on = (steps == nsteps - 1)
        print_chemistry_on = (steps == nsteps - 1)
        status = phreeqc_rm.SetSelectedOutputOn(print_selected_output_on)
        status = phreeqc_rm.SetPrintChemistryOn(print_chemistry_on, False, False)  # workers, initial_phreeqc, utility
        status = phreeqc_rm.SetConcentrations(c_dbl_vect)         # Transported concentrations
        time += time_step
        status = phreeqc_rm.SetTime(time)

        # # Run cells with transported conditions
        # message = 'Beginning reaction calculation               {} days\n'.format(time * phreeqc_rm.GetTimeConversion())
        # phreeqc_rm.LogMessage(message)
        # phreeqc_rm.ScreenMessage(message)
        status = phreeqc_rm.RunCells()

        # Transfer data from PhreeqcRM for transport
        #status = phreeqc_rm.GetConcentrations(c_dbl_vect)
        c_dbl_vect = phreeqc_rm.GetConcentrations()
        
    # Clean up
    status = phreeqc_rm.CloseFiles()
    status = phreeqc_rm.MpiWorkerBreak()
    # print("Success.")

    phreeqc_rm = None  # force cleanup of PhreeqcRM instance
    return

def simple_advection(c, bc_conc, ncomps, nxyz, dim):
    """
    TODO
    """
    for i in range(nxyz - 1, 0, -1):
        for j in range(ncomps):
            c[j * nxyz + i] = c[j * nxyz + i - 1]              # component j
    
    # Cell zero gets boundary condition
    for j in range(ncomps):
        c[j * nxyz] = bc_conc[j * dim];                        # component j


def run_baseline():
    simple_advect(nthreads=1)

def run_candidate():
    simple_advect(nthreads=2)


def time_it(func, repeats=REPEATS, warmup=WARMUP):
    """Return the median wall-clock time (seconds) over `repeats` runs."""
    for _ in range(warmup):
        func()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        func()
        samples.append(time.perf_counter() - start)
    return statistics.median(samples)

@pytest.mark.skipif(
    not phreeqcrm.has_openmp(),
      reason="OpenMP is not available"
)
@pytest.mark.skipif(
    os.environ.get("SKIP_OPENMP_SPEEDUP_TEST") == "1",
    reason="Speedup test disabled for this CI environment",
)
def test_candidate_is_at_least_20_percent_faster():
    # Time them interleaved-in-spirit: same process, same conditions.
    baseline = time_it(run_baseline)
    candidate = time_it(run_candidate)

    improvement = (baseline - candidate) / baseline
    print(
        f"baseline={baseline:.6f}s candidate={candidate:.6f}s "
        f"improvement={improvement:.1%}"
    )

    assert improvement >= MIN_SPEEDUP, (
        f"Expected >= {MIN_SPEEDUP:.0%} speedup, got {improvement:.1%} "
        f"(baseline {baseline:.6f}s, candidate {candidate:.6f}s)"
    )
