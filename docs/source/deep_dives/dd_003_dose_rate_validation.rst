.. _deep-dive-dose-rate-validation:

Dose rate: the VRT modes against the analog decay
=================================================

*Study of December 2026, opengate 10.1.2 (development version), Geant4
11.4.3, radionuclide-data 0.1.1 (decay data: ENSDF, then ICRP 107).*

Goal
----

**Check that the fast modes of** ``opengate_dose_rate`` **give the same dose
as a simulation of the radioactive decay itself, and measure how much faster
they are.**

``opengate_dose_rate`` computes the absorbed dose in a patient from a CT and an
activity image (see :ref:`dose_rate_vrt_label`). It has two ways:

* **analog**: the source emits the ion (e.g. Lu177), and Geant4 simulates its
  decay and all the particles;
* **VRT** (variance reduction): two simulations, added. ``e-``: the electrons
  of the decay data (the beta spectrum, the conversion and Auger electrons),
  scored along their tracks, with their bremsstrahlung. ``gamma_tle``: the
  gamma and X-ray lines, scored with the track length estimator (TLE).

VRT is faster, but makes approximations: the emissions are read from tables
instead of being simulated, the lines below 1 keV are skipped, no recoil,
the TLE for the photons, a 1 m cut for the electrons.

**Both start from ENSDF, but they do not emit the same.** The VRT modes read
the lines and the beta spectra of the IAEA ENSDF tables (radionuclide-data,
downloaded in November 2026). Geant4 reads the nuclear levels and the gamma
lines from its own files, derived from an earlier ENSDF version
(PhotonEvaporation, RadioactiveDecay), and computes the rest during the
simulation: the shape of the beta spectra, and the atomic relaxation after a
conversion or an electron capture (the Auger electrons and X-rays, down to a
few tens of eV). So the photons agree closely, the electrons less (Table 1). This deep dive measures their effect on the organ and lesion
doses of a patient, for five radionuclides: Lu177, Y90, Tc99m, I131 and
In111.

Summary and recommendation
--------------------------

* **Lu177, Y90 and I131: VRT agrees with the analog decay within about
  1 %** in the organs and lesions (2 mm dose voxels): Lu177 and Y90 -0.5 to
  -1.3 %, I131 +0.3 to +1.0 %. **Tc99m and In111: up to -3 and -4 %** where
  the electrons give most of the dose (kidneys, bladder, lesions); within
  1 % in the liver (Figure 2, Table 2).
* **Almost all of the difference comes from the emissions, not from the
  transport.** The electron energy per decay of the ENSDF tables (lines above
  1 keV) differs from what the Geant4 decay emits: -1.1 % for Lu177, -1.0 % for Y90,
  -3.5 % for Tc99m, +0.7 % for I131, -5.6 % for In111 (Table 1). The
  electron part of the VRT dose differs from the analog one by the same
  amount (Table 4). Once the VRT doses are corrected for these emission
  ratios, VRT and analog agree within 1.2 % in all the VOI but the bowel,
  and the 10 mm lesions agree within their uncertainty (Table 3).
* **The photon part** is up to 0.9 % higher with VRT in the organs; the
  emissions explain at most 0.2 % of it, the rest comes from the TLE.
* **For Tc99m and In111**, most of the electron difference comes from the
  electrons below 1 keV, which VRT skips (Auger electrons of the outer
  shells): -2.7 % and -3.3 % of the electron energy. For In111, ENSDF also
  gives 2.4 % less electron energy above 1 keV than Geant4 (the 145 keV
  conversion line). Where the electrons give most of the dose (kidneys,
  bladder, lesions), the In111 dose is 2 to 4 % lower with VRT.
* **The dose grid does not change this**: on a 4 mm grid, the corrected
  differences are the same as on the 2 mm grid, within 0.3 % in the organs
  (Table 6).
* **VRT is 8 to 20 times faster** for 1 % on the mean dose of an organ
  (Y90: 3 to 4 times), and up to 30 times for a 20 mm lesion (Table 5).
* Use VRT. Keep in mind that the reference is what the Geant4 decay emits,
  which is not the truth either: the beta spectrum shape, the conversion
  electrons and the atomic relaxation are computed differently, and 1 to 5 %
  on the electron energy is within what separates the decay data sets (see
  :ref:`deep-dive-radionuclide-data`).

How to
------

.. code:: bash

   # VRT (default): e- and gamma_tle, merged
   opengate_dose_rate param.json --radionuclide Lu177
   # analog: the ion and its decay (Geant4)
   opengate_dose_rate param.json --radionuclide Lu177 --mode analog

The comparison of this deep dive can be run again with the advanced test
``test158`` (``opengate/tests/src/advanced_tests/dose_rate``, see its
README): ``test158a`` compares the emissions of Geant4 and of the decay
data, ``test158b`` the VRT doses with a stored analog reference, and
``test158c`` computes that reference on a cluster.

Method
------

* **Patient**: the patient of :ref:`deep-dive-regular-navigation` (thorax to
  pelvis, native CT 0.98 x 0.98 x 1.5 mm), with the PET as the activity on a
  2 mm grid (the native PET grid). Organs from TotalSegmentator: liver,
  kidneys, spleen, lungs, heart, lumbar spine, bowel, bladder, prostate, and
  the 20 segmented lesions (one VOI).
* **Artificial lesions**: spheres of 10, 20 and 40 mm in the liver and the
  lungs, 10 and 20 mm in the lumbar spine (40 mm does not fit in a
  vertebra), at 10 times the mean activity concentration of their host. The
  CT is not changed: a lung lesion has the lung density (Figure 1).
* **Analog (reference)**: the ion source, Geant4 radioactive decay
  (``G4RadioactiveDecay`` 6.1.2, ``G4PhotonEvaporation`` 6.1.2), ``G4EmStandardPhysics_option3``,
  production cut 0.1 mm in the CT, nested navigation, ``DoseActor``.
* **VRT**: ``opengate_dose_rate`` as it is used (``e-`` and ``gamma_tle``,
  default settings, decay data ENSDF then ICRP 107, lines above 1 keV).
* **One decay of the parent.** The reference is the dose of one decay of the
  activity image's radionuclide, as for VRT. In Geant4, 1.08 % of the I131
  decays go through Xe131m (11.9 days), which decays in the same event: the
  dose of Xe131m, simulated apart, is subtracted. The Tc99m daughter
  (Tc99, 2 x 10\ :sup:`5` years) does not decay in the simulation.
* **Dose**: mean dose per decay in each VOI (mean of the voxel doses), on the
  2 mm activity grid. The same campaigns were also run with the activity
  resampled to 4 mm (dose on the 4 mm grid, Table 6), without the electron
  and photon split.
* **Uncertainty**: each campaign is split in jobs (analog: 100 jobs, VRT: 20
  jobs); the uncertainty is the standard error of the mean over the jobs,
  computed on the VOI dose (it includes the correlations between voxels).
  Analog: 2 to 3 x 10\ :sup:`8` decays per radionuclide, 0.02 % on the
  liver. Uncertainties are 1 sigma.
* **Emissions** (Table 1): a point ion source in water, 10\ :sup:`6` decays,
  the energy of the electrons and photons created by the decay, against the
  lines of the decay data (as ``test158a``).
* **Electron and photon parts** (Table 4): an analog run where the photons
  of the decay are killed at their first interaction (a
  ``KillAccordingProcessesActor`` with a filter on the particle and its
  creator process) and their steps are not scored. This gives the electron
  part of the analog dose; the photon part is the total minus the electron
  part.
* **Times**: the tracking time of the jobs, one thread each, on the CC-IN2P3
  cluster (Intel Xeon nodes of several kinds). The time for 1 % is
  T (u / 1 %)\ :sup:`2`.

.. figure:: figures/dd_003/fig_data.png
   :width: 80%

   **Figure 1.** A coronal slice of the patient through the 20 mm liver
   lesion. Left: CT, with the VOI (blue) and the artificial lesions (orange).
   Right: the activity (log scale), with the artificial lesions.

Results
-------

Emissions
~~~~~~~~~

.. list-table:: **Table 1.** Energy emitted per decay of the parent (keV): Geant4 (ion source, 10\ :sup:`6` decays) and the decay data of the VRT modes (ENSDF, lines above 1 keV). Ratio: decay data / Geant4 (all) - 1 (%).
   :header-rows: 1

   * -
     - e- Geant4
     - e- Geant4 ≥ 1 keV
     - e- data
     - e- ratio
     - photons Geant4
     - photons data
     - photons ratio
   * - Lu177
     - 147.89
     - 147.75
     - 146.28
     - -1.09
     - 33.58
     - 33.51
     - -0.20
   * - Y90
     - 934.35
     - 934.35
     - 924.88
     - -1.01
     - 0.00
     - 0.00
     - -
   * - Tc99m
     - 16.23
     - 15.79
     - 15.66
     - -3.47
     - 126.45
     - 126.48
     - +0.02
   * - I131
     - 192.01
     - 191.92
     - 193.27
     - +0.66
     - 381.16
     - 381.88
     - +0.19
   * - In111
     - 34.67
     - 33.52
     - 32.72
     - -5.62
     - 405.43
     - 405.87
     - +0.11

* **Photons**: the decay data and Geant4 agree within 0.2 % in energy per
  decay.
* **Electrons**: the beta spectra of Geant4 are about 1 % harder than the
  ENSDF ones (Lu177, Y90). For Tc99m and In111, Geant4 emits many electrons
  below 1 keV (6.8 and 8.8 electrons per decay in all): 0.44 keV
  (2.7 %) and 1.15 keV (3.3 %) of the electron energy. VRT skips them
  (``min_line_energy_keV``).
* Geant4 11.4.2 had harder beta spectra (Lu177: 149.1 keV per decay instead
  of 147.9): the analog reference depends on the Geant4 version.

Doses
~~~~~

.. list-table:: **Table 2.** VRT / analog - 1 (%), dose per decay in each VOI, 2 mm, ± 1 sigma. Last row: the photon part of the VRT liver dose.
   :header-rows: 1

   * - VOI
     - Lu177
     - Y90
     - Tc99m
     - I131
     - In111
   * - liver
     - -0.91 ± 0.02
     - -1.06 ± 0.02
     - -0.26 ± 0.02
     - +0.67 ± 0.02
     - -0.72 ± 0.02
   * - kidney l
     - -1.00 ± 0.03
     - -0.97 ± 0.03
     - -1.37 ± 0.04
     - +0.72 ± 0.03
     - -2.12 ± 0.03
   * - kidney r
     - -1.02 ± 0.03
     - -1.05 ± 0.03
     - -1.31 ± 0.04
     - +0.65 ± 0.04
     - -2.12 ± 0.04
   * - spleen
     - -0.96 ± 0.04
     - -1.03 ± 0.04
     - -0.66 ± 0.05
     - +0.67 ± 0.04
     - -1.21 ± 0.04
   * - lungs
     - -0.92 ± 0.05
     - -1.01 ± 0.04
     - -0.56 ± 0.06
     - +0.72 ± 0.05
     - -1.07 ± 0.04
   * - bladder
     - -1.01 ± 0.05
     - -0.94 ± 0.05
     - -1.90 ± 0.07
     - +0.65 ± 0.05
     - -3.09 ± 0.07
   * - prostate
     - -0.76 ± 0.31
     - -1.00 ± 0.30
     - +0.56 ± 0.20
     - +0.27 ± 0.24
     - -0.17 ± 0.20
   * - heart
     - -0.90 ± 0.08
     - -0.98 ± 0.10
     - +0.25 ± 0.06
     - +0.67 ± 0.07
     - +0.13 ± 0.06
   * - lumbar spine
     - -0.45 ± 0.11
     - -1.25 ± 0.15
     - +0.44 ± 0.06
     - +0.75 ± 0.07
     - +0.62 ± 0.06
   * - bowel
     - -1.48 ± 0.16
     - -0.85 ± 0.04
     - -5.04 ± 0.14
     - +0.56 ± 0.10
     - -3.87 ± 0.12
   * - lesions
     - -0.95 ± 0.05
     - -1.03 ± 0.06
     - -1.36 ± 0.07
     - +0.74 ± 0.05
     - -2.43 ± 0.06
   * - liver 40
     - -1.02 ± 0.05
     - -0.89 ± 0.05
     - -1.78 ± 0.08
     - +0.70 ± 0.05
     - -2.93 ± 0.06
   * - liver 20
     - -1.03 ± 0.17
     - -0.79 ± 0.15
     - -2.26 ± 0.26
     - +0.76 ± 0.17
     - -4.00 ± 0.20
   * - liver 10
     - -1.18 ± 0.44
     - -0.29 ± 0.42
     - -2.88 ± 0.81
     - +0.67 ± 0.45
     - -3.35 ± 0.60
   * - lung 40
     - -0.96 ± 0.15
     - -0.52 ± 0.13
     - -2.43 ± 0.23
     - +0.79 ± 0.17
     - -3.13 ± 0.22
   * - lung 20
     - -1.14 ± 0.39
     - -0.75 ± 0.39
     - -2.69 ± 0.81
     - +1.00 ± 0.52
     - -3.73 ± 0.75
   * - lung 10
     - -0.34 ± 1.01
     - -0.95 ± 1.06
     - +1.24 ± 2.52
     - +1.46 ± 1.54
     - -1.49 ± 1.96
   * - spine 20
     - -1.08 ± 0.36
     - -0.86 ± 0.36
     - -1.51 ± 0.39
     - +1.02 ± 0.39
     - -1.70 ± 0.31
   * - spine 10
     - -1.22 ± 1.17
     - -1.25 ± 0.91
     - -1.97 ± 1.03
     - +2.06 ± 0.92
     - -0.18 ± 0.89
   * - photons (liver)
     - 7 %
     - 0 %
     - 73 %
     - 38 %
     - 81 %

.. list-table:: **Table 3.** Same as Table 2, the VRT electron and photon doses divided by the emission ratios of Table 1.
   :header-rows: 1

   * - VOI
     - Lu177
     - Y90
     - Tc99m
     - I131
     - In111
   * - liver
     - +0.12 ± 0.02
     - -0.05 ± 0.02
     - +0.68 ± 0.02
     - +0.19 ± 0.02
     - +0.29 ± 0.02
   * - kidney l
     - +0.06 ± 0.03
     - +0.04 ± 0.03
     - +0.38 ± 0.04
     - +0.15 ± 0.03
     - -0.09 ± 0.03
   * - kidney r
     - +0.04 ± 0.03
     - -0.03 ± 0.03
     - +0.40 ± 0.04
     - +0.09 ± 0.04
     - -0.15 ± 0.04
   * - spleen
     - +0.09 ± 0.04
     - -0.02 ± 0.04
     - +0.55 ± 0.05
     - +0.15 ± 0.04
     - +0.12 ± 0.04
   * - lungs
     - +0.12 ± 0.05
     - -0.00 ± 0.04
     - +0.62 ± 0.06
     - +0.21 ± 0.05
     - +0.27 ± 0.04
   * - bladder
     - +0.06 ± 0.05
     - +0.07 ± 0.05
     - +0.30 ± 0.07
     - +0.05 ± 0.05
     - -0.40 ± 0.07
   * - prostate
     - +0.23 ± 0.31
     - +0.01 ± 0.30
     - +1.19 ± 0.20
     - -0.15 ± 0.24
     - +0.43 ± 0.20
   * - heart
     - +0.06 ± 0.08
     - +0.04 ± 0.10
     - +0.73 ± 0.06
     - +0.28 ± 0.07
     - +0.61 ± 0.06
   * - lumbar spine
     - +0.36 ± 0.11
     - -0.24 ± 0.15
     - +0.62 ± 0.06
     - +0.44 ± 0.07
     - +0.77 ± 0.06
   * - bowel
     - -0.44 ± 0.16
     - +0.17 ± 0.04
     - -3.50 ± 0.14
     - +0.06 ± 0.10
     - -1.99 ± 0.12
   * - lesions
     - +0.11 ± 0.05
     - -0.02 ± 0.06
     - +0.25 ± 0.07
     - +0.17 ± 0.05
     - -0.52 ± 0.06
   * - liver 40
     - +0.05 ± 0.05
     - +0.12 ± 0.05
     - +0.33 ± 0.08
     - +0.10 ± 0.05
     - -0.38 ± 0.06
   * - liver 20
     - +0.05 ± 0.17
     - +0.23 ± 0.15
     - +0.10 ± 0.26
     - +0.15 ± 0.17
     - -0.96 ± 0.20
   * - liver 10
     - -0.10 ± 0.44
     - +0.73 ± 0.42
     - -0.56 ± 0.81
     - +0.06 ± 0.45
     - -0.28 ± 0.60
   * - lung 40
     - +0.12 ± 0.15
     - +0.50 ± 0.13
     - +0.08 ± 0.23
     - +0.17 ± 0.17
     - +0.26 ± 0.22
   * - lung 20
     - -0.06 ± 0.39
     - +0.26 ± 0.39
     - +0.14 ± 0.81
     - +0.36 ± 0.52
     - +0.33 ± 0.75
   * - lung 10
     - +0.76 ± 1.01
     - +0.07 ± 1.06
     - +4.30 ± 2.52
     - +0.82 ± 1.54
     - +2.89 ± 1.96
   * - spine 20
     - -0.03 ± 0.36
     - +0.15 ± 0.36
     - -0.18 ± 0.39
     - +0.48 ± 0.39
     - -0.06 ± 0.31
   * - spine 10
     - -0.19 ± 1.17
     - -0.24 ± 0.91
     - -0.81 ± 1.03
     - +1.53 ± 0.92
     - +1.31 ± 0.89

.. figure:: figures/dd_003/fig_vrt_vs_analog.png
   :width: 100%

   **Figure 2.** VRT / analog - 1 per VOI, 2 mm, ± 1 sigma. Open: as
   computed. Filled: the VRT electron and photon doses divided by the
   emission ratios of Table 1. Gray band: ± 1 %.

* **Lu177 and Y90**: -1 % everywhere, as the electron emission. Corrected:
  within 0.5 %, the 10 mm lesions within their uncertainty.
* **I131**: +0.7 % everywhere: here ENSDF gives more electron energy than
  Geant4. Corrected: within 0.5 %, the small lesions within their
  uncertainty.
* **Tc99m and In111**: the difference follows the electron fraction of the
  dose: small in the liver (73 and 81 % photons), larger in the kidneys,
  the bladder and the lesions, where the local electrons dominate.
  Corrected: within 1.2 %, but the bowel and the 10 mm lesions (within
  their uncertainty).
* **The bowel** (Tc99m -5.0 %, In111 -3.9 %): 5.5 % of its voxels are gas
  (HU < -500), with 3 % of its activity. The VOI dose is the mean of the
  voxel doses, so these very light voxels weigh a lot. In the tissue voxels,
  Tc99m: -0.25 %; in the gas voxels: -14 %; mass-weighted: -0.55 %. In gas,
  the energetic electrons leave the voxel, and the local dose comes from the
  low energy electrons, where VRT skips the lines below 1 keV. Report
  mass-weighted doses for a VOI with gas.
* The 10 mm lesions are within their uncertainty (1 to 3 %).

.. figure:: figures/dd_003/fig_profiles.png
   :width: 100%

   **Figure 3.** Dose per decay along a line through the 20 mm liver lesion
   (mean over a band of 10 mm), analog and VRT (not corrected), 2 mm. Bottom:
   VRT / analog - 1, with the analog uncertainty (± 2 sigma). In111: -4 % in
   the lesion, where the electrons give half of the dose.

Electron and photon parts
~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table:: **Table 4.** Electron and photon parts, VRT / analog - 1 (%), 2 mm. Expected: the emission ratio of Table 1. I131: Xe131m subtracted.
   :header-rows: 1

   * -
     - e- expected
     - e- liver
     - e- kidney left
     - photons expected
     - photons liver
     - photons kidney left
   * - Lu177
     - -1.09
     - -1.04 ± 0.03
     - -1.13 ± 0.04
     - -0.20
     - +0.74 ± 0.44
     - +3.49 ± 1.62
   * - Tc99m
     - -3.47
     - -3.04 ± 0.06
     - -2.89 ± 0.08
     - +0.02
     - +0.80 ± 0.04
     - +0.18 ± 0.10
   * - I131
     - +0.66
     - +0.69 ± 0.03
     - +0.69 ± 0.06
     - +0.19
     - +0.65 ± 0.07
     - +0.85 ± 0.27
   * - In111
     - -5.62
     - -5.66 ± 0.08
     - -5.71 ± 0.08
     - +0.11
     - +0.48 ± 0.03
     - +0.02 ± 0.07

* **Electrons**: VRT / analog - 1 equals the emission ratio within 0.05 %
  for Lu177, I131 and In111. Tc99m: -3.0 % for -3.5 % expected (liver):
  0.4 % less than the emissions predict, not studied further.
* **Photons**: +0.5 to +0.8 % in the liver, for -0.2 to +0.2 % expected from
  the emissions. The rest (about +0.4 to +0.9 %) comes from the TLE scoring.
  It is small, and was not studied further here. (Lu177: the photons give 3 %
  of the kidney dose, so their part is not precise.)

Efficiency
~~~~~~~~~~

.. list-table:: **Table 5.** CPU time (s, one thread) for 1 % on the mean dose of a VOI, analog / VRT (speed-up), 2 mm. VRT: the e- and gamma_tle times that give 1 % on the sum in the shortest total time.
   :header-rows: 1

   * -
     - liver
     - kidney left
     - lesions
     - liver 20 mm
   * - Lu177
     - 65 / 5.4 (x 12)
     - 119 / 8.9 (x 13)
     - 289 / 22.2 (x 13)
     - 3006 / 275.7 (x 11)
   * - Y90
     - 60 / 14.9 (x 4)
     - 109 / 31.7 (x 3)
     - 300 / 106.0 (x 3)
     - 2644 / 733.3 (x 4)
   * - Tc99m
     - 71 / 9.1 (x 8)
     - 241 / 18.4 (x 13)
     - 673 / 39.4 (x 17)
     - 7542 / 398.8 (x 19)
   * - I131
     - 111 / 6.4 (x 17)
     - 167 / 9.7 (x 17)
     - 508 / 28.3 (x 18)
     - 4197 / 226.5 (x 19)
   * - In111
     - 132 / 15.7 (x 8)
     - 326 / 28.4 (x 11)
     - 903 / 85.6 (x 11)
     - 13587 / 414.1 (x 33)

* For an organ, VRT reaches 1 % 8 to 20 times faster than the analog
  decay, and the gain grows for the small lesions (In111: x 33). Y90 gains
  less (x 3 to 4): almost all its dose is electrons, which both ways simulate
  one by one.
* The analog decay is slow for In111 and I131 (500 to 700 decays per second
  and per thread): many photons and a 0.1 mm cut.
* The VRT time is split between ``e-`` and ``gamma_tle`` to reach 1 % on the
  sum in the shortest time: for Lu177, most of it goes to the electrons; for
  In111 and Tc99m, to the photons. With ``opengate_dose_rate``, the number of
  electrons is set by ``e_factor``.

Dose grid: 2 and 4 mm
~~~~~~~~~~~~~~~~~~~~~

.. list-table:: **Table 6.** 2 mm / 4 mm dose grid: corrected VRT / analog - 1 (%), VRT CPU time for 1 % on the liver (s), and the analog dose of the 20 mm liver lesion, 4 mm / 2 mm.
   :header-rows: 1

   * -
     - liver
     - kidney left
     - lesions
     - liver 20 mm
     - lung 20 mm
     - VRT 1 % liver (s)
     - liver 20 mm, 4 / 2 mm
   * - Lu177
     - +0.1 / +0.1
     - +0.1 / +0.0
     - +0.1 / +0.0
     - +0.0 / +0.0
     - -0.1 / +0.6
     - 5.4 / 5.1
     - 0.938
   * - Y90
     - -0.0 / -0.0
     - +0.0 / +0.0
     - -0.0 / +0.1
     - +0.2 / -0.1
     - +0.3 / +1.7
     - 14.9 / 10.7
     - 0.939
   * - Tc99m
     - +0.7 / +0.7
     - +0.4 / +0.4
     - +0.2 / +0.4
     - +0.1 / -0.3
     - +0.1 / +0.3
     - 9.1 / 6.6
     - 0.958
   * - I131
     - +0.2 / +0.1
     - +0.1 / +0.2
     - +0.2 / +0.2
     - +0.1 / +0.3
     - +0.4 / -0.1
     - 6.4 / 8.0
     - 0.944
   * - In111
     - +0.3 / +0.2
     - -0.1 / -0.2
     - -0.5 / -0.5
     - -1.0 / -0.4
     - +0.3 / -0.6
     - 15.7 / 17.0
     - 0.952

* The corrected differences do not depend on the grid: in the organs and
  the lesions, 2 and 4 mm agree within 0.3 %. The 20 mm spheres differ by
  up to 1.4 % (Y90, lung: 2.5 times the uncertainty of the difference).
* The VRT time for 1 % on the liver is about the same on both grids (5 to
  17 s).
* The coarser grid lowers the dose of the 20 mm liver lesion by 4 to 6 %
  (partial volume), for the analog decay and for VRT alike.

Limits and discussion
---------------------

* One patient; 2 mm grid, checked at 4 mm.
* The reference is what the Geant4 decay emits, which is not the truth:
  the 1 to 5 % differences above come from the way each side produces the
  electrons (beta spectrum shape, conversion coefficients, atomic
  relaxation), from the same ENSDF evaluation (see
  :ref:`deep-dive-radionuclide-data`). They depend on the Geant4 version:
  from 11.4.2 to 11.4.3, the beta spectra changed by about 1 %.
* The lines below 1 keV that VRT skips matter for Auger emitters (In111:
  3.3 % of the electron energy). A lower ``min_line_energy_keV`` adds them,
  at the cost of many events (ICRP 107 lists lines of a few tens of eV).
* The daughters are not included (I131 -> Xe131m, 1.08 % of the decays).
  Radionuclides with a chain in equilibrium (Ac225) can only be run in analog
  mode.
* The VOI dose is the mean of the voxel doses: it gives a large weight to
  the gas voxels (bowel). A mass-weighted mean is more robust.
* The TLE gives up to about 0.9 % more photon dose than the analog scoring
  in the organs; not studied further here.

How to reproduce
----------------

The scripts are in `opengate/contrib/dose/deep_dive_003
<https://github.com/OpenGATE/opengate/tree/master/opengate/contrib/dose/deep_dive_003>`_,
with a readme, and the advanced test ``test158`` gives the same comparison.
The patient is that of :ref:`deep-dive-regular-navigation`; the images
used here (anonymised CT, activity with the artificial lesions, VOIs) and
the analog references can be downloaded (`data_dose_rate_p009.zip
<https://www.creatis.insa-lyon.fr/~dsarrut/opengate_dose_rate_data/data_dose_rate_p009.zip>`_, 210 MB). The analog campaigns take about 60 to 100 CPU hours per
radionuclide (2 mm), the VRT ones a few CPU hours; they ran on the CC-IN2P3
cluster.
