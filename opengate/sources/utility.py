from box import Box
import pathlib
import numpy as np
import json
import radionuclide_data as rd

from ..utility import g4_units
from ..exception import fatal, warning

gate_source_path = pathlib.Path(__file__).parent.resolve()

# http://www.lnhb.fr/nuclear-data/module-lara/
all_beta_plus_radionuclides = [
    "F18",
    "Ga68",
    "Zr89",
    "Na22",
    "C11",
    "N13",
    "O15",
    "Rb82",
]

# The decay data come from the package radionuclide-data
# (https://github.com/OpenGATE/radionuclide-data), see the deep dive
# "Radionuclide decay data: ICRP 107, ENSDF and DDEP compared".
# "radar" is not in this package: beta- spectra of RADAR
# (opengate/data/rad_beta_spectrum.json) and beta+ spectra of LNHB
# (opengate/sources/beta_plus_spectra).
# get_spectrum and set_source_energy_spectrum have no default database: the
# choice changes the yields by several % (Lu177: ICRP 107 is 3 to 6 % above
# ENSDF and DDEP), so it must be written in the script.
# DEFAULT_DATABASE is the default of the tools (opengate_dose_rate, SPECT
# config), which record it in their parameters: ENSDF, the data of the
# radioactive decay of Geant4 (a source with a spectrum emits the same as an
# ion source), and ICRP 107 when ENSDF has no absolute intensities.
DEFAULT_DATABASE = ["ensdf", "icrp107"]
RADIONUCLIDE_DATABASES = ["icrp107", "ensdf", "ddep"]
ALL_DATABASES = RADIONUCLIDE_DATABASES + ["radar"]
DEFAULT_SPECTRUM_TYPE = "gamma"

# spectrum types: the emission types of radionuclide-data, the names used by
# the former icrp107-database package, and "b-spectra" (continuous beta spectrum)
emission_types = {
    "gamma": "gamma",
    "X": "X",
    "annihilation": "annihilation",
    "beta-": "beta-",
    "e-": "beta-",
    "betaD": "beta-",  # ICRP 107 delayed fission betas (type "DB")
    "beta+": "beta+",
    "e+": "beta+",
    "ce": "ce",
    "IE": "ce",
    "auger": "auger",
    "alpha": "alpha",
    "alpha recoil": "alpha_recoil",
    "alpha_recoil": "alpha_recoil",
    "fission": "fission_fragment",
    "fission_fragment": "fission_fragment",
    "neutron": "neutron",
}
icrp107_emissions = list(emission_types) + ["b-spectra"]


def _check_database(database):
    """database: a name or a list of names (tried in order). 'radar' alone only.
    There is no default: None is an error."""
    if database is None:
        fatal(
            "No database given for the radionuclide spectrum: set database to "
            f"one of {ALL_DATABASES} or a list of them. The yields differ by "
            'several %. "ensdf" is the data of the radioactive decay of Geant4 '
            '(as an ion source), "icrp107" the data of the ICRP dose '
            'coefficients, "ddep" the metrology tables (LNHB). For example '
            'database="ensdf", or ["ensdf", "icrp107"] (ICRP 107 when ENSDF has '
            "no absolute intensities)."
        )
    dbs = [database] if isinstance(database, str) else list(database)
    dbs = [db.lower() for db in dbs]
    for db in dbs:
        if db not in ALL_DATABASES:
            fatal(f"Unknown database '{db}', must be one of {ALL_DATABASES}")
    if "radar" in dbs and len(dbs) > 1:
        fatal('The database "radar" cannot be in a list of databases')
    return dbs[0] if len(dbs) == 1 else dbs


def get_spectrum(
    rad_name: str, spectrum_type=DEFAULT_SPECTRUM_TYPE, database=None
) -> Box:
    """
    Retrieve the spectrum of a given radionuclide from the specified database.

    Parameters
    ----------
    rad_name : str
        The name of the radionuclide, e.g. "Tc99m", "Lu177", "Lu-177", "Ir192m2".

    spectrum_type : str, optional
        The type of spectrum to retrieve. Default is "gamma".
        Discrete lines: "gamma", "X", "annihilation", "beta-" (e-), "beta+" (e+),
        "ce" (IE), "auger", "alpha", "alpha recoil", "fission", "neutron",
        "betaD" (ICRP 107 only). For "beta-" and "beta+", the lines are the mean
        energies of the beta branches.
        Continuous spectrum: "b-spectra", returned as a histogram (see Returns).
        To set a source, use :py:func:`set_source_energy_spectrum` instead.

    database : str or list of str
        The database to retrieve the spectrum from. Required: there is no
        default (the yields differ by several % between the databases).
        - "icrp107": ICRP 107 (2008), all types, 1252 radionuclides.
        - "ensdf": ENSDF (IAEA), all types, about 1700 radionuclides.
        - "ddep": DDEP (LNHB), photon and alpha lines, about 230 radionuclides.
        - "radar": beta- spectra from RADAR, beta+ spectra from LNHB (for
          "e+": the raw LNHB table). For gammas, "radar" is an old name of "ddep".
        A list, e.g. ["ddep", "ensdf", "icrp107"], uses the first database that
        has the radionuclide and the type.

    Returns
    -------
    Box
        Lines: "energies" (in Geant4 units), "weights" (per decay),
        "half_life" (in Geant4 units) and "database" (the one used).
        "b-spectra": "energy_bin_edges" (n+1), "weights" (n, mean dN/dE in each
        bin, per decay and per MeV), "yields" (n, betas per decay in each bin),
        "energies" (n, bin centers), "half_life" and "database".

    Raises
    ------
    fatal
        If the radionuclide or the type is not in the database.
    """
    if spectrum_type == "b-spectra":
        try:
            if _check_database(database) == "radar":
                return __get_radar_spectrum(rad_name, spectrum_type)
            return __get_beta_histogram(rad_name, None, _check_database(database))
        except (rd.NotInDatabase, ValueError) as e:
            fatal(f"get_spectrum: {e}")
    database = _check_database(database)
    if database == "radar":
        return __get_radar_spectrum(rad_name, spectrum_type)
    try:
        if spectrum_type not in emission_types:
            fatal(
                f"Unknown spectrum type '{spectrum_type}', must be one of "
                f"{icrp107_emissions}"
            )
        kind = emission_types[spectrum_type]
        t = rd.lines(rad_name, kind, database, columns=True)
        energies, weights = __select_lines(t, spectrum_type)
        return Box(
            {
                "energies": energies * g4_units.keV,
                "weights": weights,
                "half_life": rd.half_life(rad_name, t["database"]) * g4_units.s,
                "database": t["database"],
            }
        )
    except (rd.NotInDatabase, ValueError) as e:
        fatal(f"get_spectrum: {e}")


def __select_lines(t, spectrum_type):
    """The lines with an intensity. ICRP 107 gives the delayed fission betas in
    the beta- table (type "DB"): "betaD" selects them, "beta-" the others."""
    # with columns=True, t["energy_keV"], t["intensity"] and t["type"] are the
    # columns of the table (all the lines)
    n = len(t["energy_keV"])
    types = t["type"] if isinstance(t.get("type"), list) else [None] * n
    icrp_beta = t["database"] == "icrp107" and spectrum_type in ("beta-", "e-", "betaD")
    lines = []
    for e, i, ty in zip(t["energy_keV"], t["intensity"], types):
        if e is None or i is None:
            continue
        if icrp_beta and (ty == "DB") != (spectrum_type == "betaD"):
            continue
        lines.append((e, i))
    energies = np.array([e for e, _ in lines], dtype=float)
    weights = np.array([i for _, i in lines], dtype=float)
    return energies, weights


def __get_beta_histogram(rad_name, kind, database):
    """Continuous beta spectrum as a histogram. kind: "beta-", "beta+" or None
    (the first of beta-, beta+). ICRP 107 gives one spectrum for the nuclides
    with both beta- and beta+ (Cu64): it is used when kind is not found."""
    kinds = [kind] if kind else ["beta-", "beta+"]
    errors = []
    for k in kinds + ["beta"]:
        try:
            h = rd.spectrum_histogram(rad_name, k, database)
            break
        except rd.NotInDatabase as e:
            errors.append(str(e))
    else:
        raise rd.NotInDatabase(f"no beta spectrum ({'; '.join(errors)})")
    if h["type"] == "beta" and kind:
        warning(
            f"{rad_name}: {h['database']} gives one spectrum for beta- and beta+ "
            f"together, it is used for {kind}"
        )
    edges = h["edges_keV"]
    return Box(
        {
            "energy_bin_edges": edges * g4_units.keV,
            "energies": 0.5 * (edges[1:] + edges[:-1]) * g4_units.keV,
            # the source multiplies the weights by the bin widths: a density
            "weights": h["weights"] / (np.diff(edges) / 1000),
            "yields": h["weights"],
            "half_life": rd.half_life(rad_name, h["database"]) * g4_units.s,
            "database": h["database"],
        }
    )


def __get_radar_spectrum(rad_name, spectrum_type):
    if spectrum_type in ("beta+", "e+"):
        return __read_beta_plus_spectra(rad_name)
    if spectrum_type in ("beta-", "e-", "b-spectra"):
        return __get_rad_beta_spectrum(rad_name)
    if spectrum_type == "gamma":
        warning(
            'The gamma lines of database "radar" are DDEP values: '
            'use database="ddep" instead.'
        )
        return get_spectrum(rad_name, "gamma", "ddep")
    fatal(f'database "radar" does not contain spectrum type {spectrum_type}')


def set_source_energy_spectrum(source, rad: str, database=None) -> None:
    """
    Set the energy spectrum of a source.

    Parameters
    ----------
    source : a source
        The source to set the energy spectrum for
    rad : str
        The name of the radionuclide to use
    database : str or list of str
        The database to use (see :py:func:`get_spectrum`). Required: there is no
        default.

    Notes
    -----
    The source particle must be set before calling this function.
    If the source particle is "beta-/e-" or "beta+/e+", the function uses the
    continuous beta spectrum of the database (a histogram: the weights are the
    mean dN/dE of each energy bin, per MeV; the source multiplies them by the bin
    widths, and scales its activity by the integral, the betas per decay).
    With lines, the source scales its activity by the sum of the weights.
    Otherwise, the function uses the discrete lines for the given particle.

    """
    if source.particle in ("beta-", "e-", "beta+", "e+"):
        database = _check_database(database)
        if database == "radar":
            if source.particle in ("beta+", "e+"):
                fatal(
                    'database "radar": for beta+, use source.energy.type = "F18" '
                    f"(one of {all_beta_plus_radionuclides})"
                )
            rad_spectrum = __get_rad_beta_spectrum(rad)
            # RADAR gives the probability of each bin: the source needs densities
            rad_spectrum.weights = rad_spectrum.weights / (
                np.diff(rad_spectrum.energy_bin_edges) / g4_units.MeV
            )
        else:
            kind = "beta-" if source.particle in ("beta-", "e-") else "beta+"
            try:
                rad_spectrum = __get_beta_histogram(rad, kind, database)
            except (rd.NotInDatabase, ValueError) as e:
                fatal(f"set_source_energy_spectrum: {rad} {kind}: {e}")
        source.energy.type = "spectrum_histogram"
        source.energy.spectrum_weights = rad_spectrum.weights
        source.energy.spectrum_energy_bin_edges = rad_spectrum.energy_bin_edges
    else:
        rad_spectrum = get_spectrum(rad, source.particle, database)
        source.energy.type = "spectrum_discrete"
        source.energy.spectrum_weights = rad_spectrum.weights
        source.energy.spectrum_energies = rad_spectrum.energies


def __read_beta_plus_spectra(rad_name):
    """
    read the file downloaded from LNHB
    there are 15 lines-long header to skip
    first column is E(keV)
    second column is dNtot/dE b+
    WARNING : bins width is not uniform (need to scale for density)
    """
    if rad_name not in all_beta_plus_radionuclides:
        fatal(f"rad_name {rad_name} not in {all_beta_plus_radionuclides}")

    filename = (
        f"{gate_source_path}/beta_plus_spectra/{rad_name}/beta+_{rad_name}_tot.bs"
    )
    data = np.genfromtxt(filename, usecols=(0, 1), skip_header=15, dtype=float)
    # FIXME convert to MeV before return
    return data


def compute_bins_density(bins):
    """
    Given a list of (energy) bins center, compute the width of each bin.
    """
    lower = np.roll(bins, 1)
    lower[0] = 0
    upper = bins
    dx = upper - lower
    return dx


def get_rad_yield(rad_name):
    if rad_name not in all_beta_plus_radionuclides:
        return 1.0
    data = __read_beta_plus_spectra(rad_name)
    ene = data[:, 0] / 1000  # convert from KeV to MeV
    proba = data[:, 1]
    _, total = compute_cdf_and_total_yield(proba, ene)
    total = total * 1000  # (because was in MeV)
    return total


def compute_cdf_and_total_yield(data, bins):
    """
    Compute the CDF (Cumulative Density Function) of a list of non-uniform energy bins
    with associated probability.
    Also return the total probability.
    """
    dx = compute_bins_density(bins)
    p = data * dx
    total = p.sum()
    cdf = np.cumsum(p) / total
    return cdf, total


def __get_rad_beta_spectrum(rad: str):
    path = gate_source_path.parent / "data" / "rad_beta_spectrum.json"
    with open(path, "r") as f:
        data = json.load(f)

    if rad not in data:
        fatal(f"get_rad_beta_spectrum: {path} does not contain data for ion {rad}")

    # select data for specific ion
    data = Box(data[rad])

    bin_edges = data.energy_bin_edges
    n = len(bin_edges) - 1
    energies = [(bin_edges[i] + bin_edges[i + 1]) / 2 for i in range(n)]

    data.energy_bin_edges = np.array(data.energy_bin_edges) * g4_units.MeV
    data.weights = np.array(data.weights)
    data.energies = np.array(energies) * g4_units.MeV

    return data


def _setter_hook_generic_source_particle(self, particle):
    # The particle parameter must be a str
    if not isinstance(particle, str):
        fatal(f"the .particle user info must be a str, while it is {type(str)}")
    # if it does not start with ion, we consider this is a simple particle (gamma, e+, etc.)
    if not particle.startswith("ion"):
        return particle
    # if start with ion, it is like 'ion 9 18' with Z A E
    words = particle.split(" ")
    if len(words) > 1:
        self.ion.Z = int(words[1])
    if len(words) > 2:
        self.ion.A = int(words[2])
    if len(words) > 3:
        self.ion.E = int(words[3])
    return particle
