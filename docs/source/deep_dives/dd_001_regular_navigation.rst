.. _deep-dive-regular-navigation:

Faster voxelized CT: regular navigation and HU tolerance
========================================================

*Study of November 2026, opengate 10.1.2 (development version, with the TLE
step split of PR #1293, the opengate_dose_rate default of PR #1294 and the
decay data of PR #1298), Geant4 11.4.3. Decay data: ICRP 107.*

Goal
----

**Monte Carlo organ doses at 1 % in less than 2 minutes on one CPU core,
voxel doses at 1 % in about 40 minutes on 12 threads.**

In targeted radionuclide therapy, for example with Lu177, the absorbed dose
rate in the patient is computed by Monte Carlo from two images: a CT (the
materials and densities) and a SPECT or PET (the activity).
``opengate_dose_rate`` does it with two simulations (VRT mode, see
:ref:`dose_rate_vrt_label`):

* the **electrons** (the beta spectrum, the conversion and Auger electrons):
  they deposit their energy within a millimetre, scored along their short
  tracks;
* the **photons** (the gamma lines, and the X-rays): they cross the whole
  patient, scored with the track length estimator (TLE), which deposits
  energy in every voxel a photon crosses, not only where it interacts.

The two dose maps are then added. In a 1 mm CT, a photon makes hundreds of
steps, one per voxel boundary: most of the time goes there. This deep dive
measures how much the regular navigation saves, how to choose the HU to
material tolerance, and whether the CT can be resampled, for both
simulations.

**What to expect.** For the patient of this study (thorax to pelvis, native
CT, 4 mm dose voxels) and the recommended settings below, on one core of a
Linux workstation (Intel Xeon w5-3535X):

* the statistical uncertainty of the mean organ dose reaches 1 % in less
  than 2 min for most organs, photons and electrons together (liver: a few
  seconds, kidneys: 10 to 25 s). The longest are the organs with little
  activity: 3 min for the lumbar spine, 10 min for the prostate;
* the dose per voxel takes much longer: a median uncertainty of 1 % in the
  voxels above 10 % of the maximum dose takes about 5 h for the photons
  and 2.5 h for the electrons, so about 40 min on 12 threads.

With N threads, divide these times by about N. The initialisation (CT
materials, activity) takes about 5 s. See `Time to a given uncertainty`_.

Summary and recommendation
--------------------------

For a dose computation in a patient CT with the track length estimator
(``TLEDoseActor``, e.g. the photons of ``opengate_dose_rate``):

* Use ``voxel_navigation = "regular"`` for the CT image volume. With the
  TLE step split (``split_step_in_voxels``, on by default), the dose is the
  same as with the default nested navigation, voxel by voxel, and the
  simulation is 1.8 to 1.9 times more efficient.
* Use a density tolerance between 0.05 and 0.2 g/cm³. Below, the simulation
  is slower for no gain in precision. Above, it changes little.
* A CT resampled to 2.5 mm gives the same organ doses, 1.6 times faster. At
  5 mm, the dose in the bones and the small lesions starts to go down.
* Beware of contrast-enhanced CTs: the HU noise in the enhanced organs
  decides their material, and changes the photon dose by 1 to 2 %, more than
  any of the settings above.

* For the electrons (``e-`` mode), keep the nested navigation: the regular
  navigation gains nothing. Their dose is more sensitive to the CT: keep the
  native CT and a tolerance of 0.05 g/cm³.
* ``opengate_dose_rate`` does all this by default (``voxel_navigation =
  "auto"``): regular for the photons scored with the TLE, nested for the rest.

How to
------

.. code:: python

   ct = sim.add_volume("Image", "ct")
   ct.image = "ct.mhd"
   ct.voxel_materials, materials = HounsfieldUnit_to_material(
       sim, 0.1 * gcm3, table_materials, table_densities
   )
   # one step per material change, not per voxel
   ct.voxel_navigation = "regular"

   dose = sim.add_actor("TLEDoseActor", "dose")
   dose.attached_to = ct
   # default: the TLE deposit of a step is split among the dose voxels
   dose.split_step_in_voxels = True

With ``opengate_dose_rate``, the default ``voxel_navigation = "auto"`` uses
the regular navigation for the ``gamma_tle`` simulation (alone or in VRT
mode) and the nested navigation for the other modes. Force one with the JSON
parameter ``voxel_navigation`` or the option ``--voxel-navigation``.

See :ref:`image-volume-voxel-navigation` for the regular navigation and the
TLE section of the actors reference for the step split.

What changes, and why
---------------------

**Nested navigation** (the default) makes one step at each voxel boundary.
A photon that crosses 30 cm of a 1 mm CT makes several hundred steps, most of
them with no interaction.

**Regular navigation** (``G4PhantomParameterisation``) skips the boundaries
between voxels of the same material: one step crosses all the consecutive
voxels with the same label. The gain depends on how long these runs of equal
labels are, so on the image of labels, so on the conversion from HU to
materials.

**The HU to material conversion** (Schneider et al. 2000 tables) cuts the HU
scale into bins of fixed composition (boundaries at -120, -82, -52, -22, 8,
19, 80, 120, 200 HU, ...). The density tolerance then cuts each bin into
several materials of different density. A smaller tolerance gives more
materials, and more label changes along a track. But the composition bins set
a floor: whatever the tolerance, the CT noise (10 to 30 HU in soft tissue)
moves voxels across these boundaries.

**The TLE step split.** The TLE actor deposits, for each photon step, the
energy ``w E (mu_en/rho) rho L``. Without the split, this deposit goes to one
dose voxel. With the regular navigation, a step can cross ten dose voxels,
and one of them gets everything: the dose stays unbiased, but its variance
goes up and cancels most of the time gained. With the split, each dose voxel
crossed by the step gets its share, in proportion to the length of the step
inside it. This is exact for a photon step (its energy, the attenuation
coefficient and the density are constant along the step).

Method
------

* **Patient**: an anonymised 68Ga-PSMA PET/CT of a patient with prostate
  cancer, from a clinical database, without contrast agent. The CT
  (0.98 x 0.98 x 1.5 mm) is cropped to the thorax, abdomen and pelvis
  (52 x 32 x 62 cm, 532 x 328 x 413 voxels); outside the body the HU are set to
  air. The PET is the activity distribution (a PSMA PET is a surrogate of a
  Lu177-PSMA distribution), on a 4 mm grid. Organs from TotalSegmentator:
  liver, kidneys, spleen, lungs, heart, lumbar spine, bowel, bladder, and the
  segmented lesions.
* **Simulation**: ``opengate_dose_rate`` (``opengate.contrib.dose.doserate``),
  Lu177, decay data ICRP 107 (lines above 1 keV). ``gamma_tle`` mode: the
  gamma and X-ray lines (0.27 photons and 35.1 keV per decay), scored with the
  TLE. ``e-`` mode: the beta spectrum, and the conversion and Auger electrons
  in a second source (1.45 electrons and 148.7 keV per decay), scored analog,
  and their bremsstrahlung with the TLE. Dose grid: the activity grid (4 mm).
* **Note**: a first version of this study (same patient, same settings) used
  a beta spectrum 5 % too hard, without the conversion and Auger electrons
  (147.1 keV per decay), and the gamma lines without the X-rays (31.6 keV per
  decay). With the current sources, the electron organ doses are 1.0 to 1.2 %
  higher (lungs 1.5 %, bowel 8 %: the low energy electrons stay in the gas),
  and the photon organ doses 17 to 29 % higher: the X-rays (55 to 65 keV, and
  8 to 10 keV) deposit more of their energy near the source than the gamma
  lines. The photons give 3 to 7 % of the dose of the main organs, so the total
  changes by about 2 %. The conclusions on the navigation, the tolerance and the
  CT grid did not change (see :ref:`deep-dive-radionuclide-data`). The VRT
  modes are compared with the ``analog`` mode in
  :ref:`deep-dive-dose-rate-validation`.
* **CT grids**: the native CT, and the CT resampled to 2.5 and 5 mm.
* **Metrics**: the tracking time T; the median relative uncertainty u of the
  dose in the voxels above 10 % of the maximum; the efficiency 1 / (u² T); the
  mean dose per organ; the voxel-wise difference between two settings, in
  units of the combined uncertainty (z).
* All the timings of a table come from the same batch of jobs, one thread
  per job, on one Linux workstation (Intel Xeon w5-3535X, 20 cores, 40
  threads). Absolute times depend on the load; compare times within a table
  only.

Results
-------

Fewer steps
~~~~~~~~~~~

Before any simulation, the image of labels tells how many steps the regular
navigation saves: for straight tracks in all directions, the ratio of the
number of geometry steps (regular / nested) is the fraction of neighbour
voxels with different labels, averaged over the axes.

.. figure:: figures/dd_001/fig_step_ratio.png
   :width: 100%

   Left: predicted ratio of the geometry steps, regular / nested, vs the
   density tolerance, for several CT grids. Right: the steps per cm, regular
   (lines) and nested (dashed).

* On the native CT, the regular navigation keeps 39 % of the geometry steps
  at a tolerance of 0.05 g/cm³, and 33 % at 0.2. A tolerance of 0.01 keeps
  73 %: most of the gain is lost.
* Above about 0.1 g/cm³ the tolerance no longer matters: the floor is set by
  the composition bins of the table and the CT noise.
* A coarser CT has fewer steps with both navigations; resampling the CT is
  an even larger lever than the navigation (see below for its effect on the
  dose).

.. figure:: figures/dd_001/fig_ct_labels.png
   :width: 100%

   An axial slice of the CT and its labels (one color per material),
   tolerance 0.05 g/cm³. The soft tissue is a mosaic of labels: the CT noise
   crosses the boundaries of the composition bins (-22, 8, 19 HU, ...). The
   regular navigation only saves the steps inside the patches of the same
   color.

Same dose, about twice as efficient
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``gamma_tle`` mode, tolerance 0.05 g/cm³, 10\ :sup:`7` decays:

.. list-table::
   :header-rows: 1

   * - CT grid
     - navigation
     - T (s)
     - steps per photon
     - u
     - efficiency / nested
   * - native
     - nested
     - 750
     - 338
     - 6.6 %
     - 1
   * - native
     - regular, no split
     - 369
     - 105
     - 6.8 %
     - 1.91
   * - native
     - regular + split
     - 410
     - 106
     - 6.6 %
     - **1.84**
   * - 2.5 mm
     - nested
     - 381
     - 152
     - 6.9 %
     - 1
   * - 2.5 mm
     - regular + split
     - 245
     - 59
     - 6.4 %
     - **1.79**
   * - 5 mm
     - nested
     - 218
     - 79
     - 7.8 %
     - 1
   * - 5 mm
     - regular + split
     - 172
     - 38
     - 6.4 %
     - **1.91**

* The regular navigation is about twice as fast. Without the split, the
  dose noise goes up a little on the native CT and more on the coarser CTs:
  the efficiency is 1.9 times the nested one on the native CT, 1.3 times at
  2.5 mm, and 0.9 times at 5 mm.
* With the split, the dose of the regular navigation is the same as the dose
  of the nested navigation (with the split) in every voxel: the two
  navigations use the same random numbers, so the photons follow the same
  paths; only the number of steps changes. test157 checks it to 10\ :sup:`-10`.

.. figure:: figures/dd_001/fig_dose_profile.png
   :width: 100%

   Dose along a line through the kidneys (one row of 4 mm dose voxels),
   10\ :sup:`7` decays, the same random numbers for all. Without the split,
   the regular navigation is noisier. With the split, regular (green) and
   nested (dots) give the same dose.

Effect of the tolerance and of the CT grid on the dose
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``gamma_tle`` mode, regular navigation + split, 5 x 10\ :sup:`7` decays, two
seeds. Mean organ dose divided by the one with the native CT and the smallest
tolerance (0.01 g/cm³). The difference between the two seeds is 0.0 to 0.3 %.

.. list-table::
   :header-rows: 1

   * - CT grid
     - tolerance
     - T (s)
     - liver
     - kidneys
     - spleen
     - lungs
     - lumbar spine
     - lesions
   * - native
     - 0.01
     - 2924
     - 1
     - 1
     - 1
     - 1
     - 1
     - 1
   * - native
     - 0.05
     - 2021
     - 1.001
     - 0.999
     - 1.000
     - 1.001
     - 0.998
     - 0.998
   * - native
     - 0.2
     - 1823
     - 1.001
     - 0.999
     - 1.001
     - 1.001
     - 0.999
     - 1.000
   * - native
     - 0.5
     - 1801
     - 1.001
     - 0.998
     - 1.000
     - 0.991
     - 0.999
     - 0.998
   * - 2.5 mm
     - 0.05
     - 1256
     - 1.002
     - 0.999-1.000
     - 1.002
     - 1.001
     - 0.994
     - 0.998
   * - 5 mm
     - 0.05
     - 852
     - 1.001
     - 0.998-0.999
     - 1.002
     - 1.001
     - 0.982
     - 0.994

(2.5 and 5 mm: block mean of the native voxels. A Gaussian filter or a nearest
neighbour resampling give the same results within 0.5 %.)

* The tolerance, from 0.05 to 0.2 g/cm³, changes the organ doses by less than
  0.3 %; at 0.5, the lungs lose 0.9 %. A tolerance of 0.01 only makes the
  simulation 1.4 times slower.
* A CT resampled to 2.5 mm gives the same organ doses (0.6 % less in the spine)
  and is 1.6 times faster. At 5 mm, 2.4 times faster, the soft tissue organs
  are still within 0.2 %, but the dose in the bone (lumbar spine: -1.8 %) and in
  the small lesions (-0.6 %) goes down: partial volume of small, dense
  structures.

**Contrast-enhanced CT.** On another patient, with a contrast-enhanced CT,
the tolerance had the same small effect, but resampling the CT to 5 mm lowered
the liver, spleen and kidney doses by 1 to 2 %. This was not the voxel size:
the enhanced organs (about 105 HU) sit on the 80 and 120 HU boundaries of the
table, and 18 to 45 % of their voxels became "Marrow_Bone" (with calcium)
because of the CT noise. A resampled CT has less noise, so fewer "bone"
voxels, so a lower dose. With a nearest neighbour resampling, which keeps the
noise, the organ doses stayed within 0.5 %. With a contrast-enhanced CT, the
HU noise decides the material of the enhanced organs.

Time to a given uncertainty
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Recommended settings: native CT, tolerance 0.05 g/cm³; photons with the
regular navigation and the split, electrons with the nested navigation.
CPU times for one thread on an Intel Xeon w5-3535X (Linux), measured while
the other jobs of the batch ran on the other cores.
The uncertainty goes as 1 / sqrt(N), so the time for an uncertainty u is
T (u_measured / u)².

* **Mean organ dose.** From the difference between two seeds (5 x
  10\ :sup:`7` decays each, pooled over the tolerances 0.01 to 0.5, so
  about +-35 % on these numbers). CPU time (one thread) for 1 %:

  .. list-table::
     :header-rows: 1

     * - organ (activity fraction)
       - photons (s)
       - electrons (s)
     * - liver (15 %)
       - 8
       - < 1
     * - kidneys (9 % each)
       - 4-20
       - 3-6
     * - spleen (5 %)
       - 42
       - 9
     * - lungs (5 %)
       - 10
       - 2
     * - bowel (6 %)
       - 4
       - 82
     * - lesions (3 %)
       - 18
       - 9
     * - heart (1 %)
       - 36
       - 55
     * - lumbar spine (0.3 %)
       - 98
       - 82
     * - prostate (0.1 %)
       - 545
       - 75

  The photon dose of an organ comes from the whole body, its electron dose
  from its own activity: an organ with little activity (prostate, spine)
  needs more electrons.

* **Voxel dose.** Median uncertainty in the voxels above 10 % of the
  maximum: photons 6.6 % after 410 s (10\ :sup:`7` decays), so about 5 h
  for 1 %; electrons 2.0 % after 2431 s (10\ :sup:`8` decays), so about
  2.5 h for 1 %.

* The uncertainty given by the dose actor for an organ, computed with
  independent voxels, is too low for the photons, up to a factor of 5: with
  the TLE, one photon scores in many voxels, and their uncertainties are
  correlated. Use several seeds (or several runs) to estimate it.

Electrons
~~~~~~~~~

``e-`` mode: the beta electrons, and the conversion and Auger electrons,
scored analog (a 1 m production cut for the electrons: no secondary
electrons, the energy is deposited along the track), and their
bremsstrahlung photons, scored with the TLE.

**No gain.** On the native CT, at 0.05 g/cm³, 10\ :sup:`8` decays: 11.9
steps per electron with the nested navigation, 11.5 with the regular one. The
electron steps are limited by the physics (multiple scattering, energy loss),
not by the voxel boundaries: most Lu177 betas stop within one voxel. The
regular navigation is 5 to 7 % slower (2431 s vs 2602 s), with the same dose
(organs within 0.1 %). The same holds on the 2.5 and 5 mm CTs.

**The electron dose depends more on the CT.** Regular navigation, 5 x
10\ :sup:`7` decays, two seeds (difference between the seeds: 0.0 to
0.3 %), mean
organ dose divided by the one with the native CT and 0.01 g/cm³:

.. list-table::
   :header-rows: 1

   * - CT grid
     - tolerance
     - T (s)
     - liver
     - kidneys
     - spleen
     - lungs
     - bowel
     - lesions
   * - native
     - 0.05
     - 1356
     - 1.007
     - 0.995-0.997
     - 1.004
     - 1.003
     - 0.999
     - 0.999
   * - native
     - 0.2
     - 1346
     - 1.005
     - 0.989-0.992
     - 0.998
     - 1.005
     - 0.961
     - 0.999
   * - 2.5 mm
     - 0.05
     - 876
     - 1.010
     - 0.995-0.997
     - 1.006
     - 0.969
     - 0.925
     - 1.002
   * - 5 mm
     - 0.05
     - 610
     - 1.014
     - 0.998-0.999
     - 1.007
     - 0.911
     - 0.806
     - 1.009

(2.5 and 5 mm: block mean of the native voxels.)

* The electrons deposit their energy locally, and the dose of a deposit is
  its energy divided by the local density. In a heterogeneous tissue (the
  lungs, the bowel with its gas), a coarser CT, or a coarser tolerance, changes
  the density voxel by voxel, so the dose: -4 % in the bowel at 0.2 g/cm³,
  -9 % in the lungs and -19 % in the bowel with a 5 mm CT. In homogeneous
  organs (liver, kidneys, spleen), the dose changes by 1.4 % at most.
* The photon dose with the TLE does not have this problem: it depends on
  mu_en/rho, which changes little with the density.
* The CT grid saves less time here (x 2.2 at 5 mm): the electrons do not
  cross many voxels anyway.

Limits and discussion
---------------------

* One patient, one radionuclide (Lu177), one machine.
* No annihilation photons yet: the VRT modes of ``opengate_dose_rate``
  simulate the electrons (``e-``) and the gamma and X-ray lines (``gamma``,
  ``gamma_tle``), but not the positrons of beta+ emitters nor their
  annihilation photons. For F18, Ga68 or Cu64, use the ``analog`` mode.
* The split applies to the TLE photon steps only. The electron steps are
  short (most Lu177 betas stop in less than 1 mm) and are scored as before.
* With the ``DoseActor`` (``analog`` and ``gamma`` modes of
  ``opengate_dose_rate``), the deposit of a step goes to one point of the
  step. With the regular navigation, a photon step may cross many voxels, and
  the deposit of its interaction may land far from it: keep the nested
  navigation there.
* The regular navigation cannot be used with a dynamic image (an image that
  changes between runs), nor with several placements of the image volume.
* The gain depends on the CT: a smooth CT (low noise) has longer runs of equal
  labels, so fewer steps.
* The HU to material conversion is the weak point for contrast-enhanced CTs,
  whatever the navigation. Segmenting the enhanced organs and giving them a
  soft tissue material is one way out.

How to reproduce
----------------

The scripts are in `opengate/contrib/dose/deep_dive_001
<https://github.com/OpenGATE/opengate/tree/master/opengate/contrib/dose/deep_dive_001>`_,
with a readme: preparation of the data (crop, CT grids, activity, organs),
label statistics, the simulations (``run_all.sh``), the analyses and the
figures. They need a PET/CT with a body mask, the TotalSegmentator organs
and the lesions; the patient data are not distributed. All the simulations
take about 14 CPU hours (about 2 h on 20 cores).
