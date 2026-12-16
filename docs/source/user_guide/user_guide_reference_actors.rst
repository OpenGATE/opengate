
.. _actors-label:

Details: Actors
***************


Overview: Types of actors
-------------------------

Hits-related actors (digitizers)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

GATE contains a number of actors that work on a per-hit or per-event basis. A hit in Geant4 refers to a single interaction, i.e. with an associated position, potentially deposited energy, etc. Historically, these actors were developed to mimic the digitization chain in nuclear imaging scanners and are therefore called `digitizers`, but they are actually just actors.

Digitizers can store rich information about the particle involved in the hit, e.g. the type of particle, the kinetic properties, position, as well as information about the hit itself.

Most digitizers can be enchained so that the output of one digitizer provides the input to the next one. The :class:`~.opengate.actors.digitizers.DigitizerHitsCollectionActor` is usually the first one in such a processing chain. It simply collects every hit that occurs in a certain volume and stores in a ROOT file.

The :class:`~.opengate.actors.digitizers.PhaseSpaceActor` is actually a special case of the :class:`~.opengate.actors.digitizers.DigitizerHitsCollectionActor` that stores only certain hits in a volume, rather than all, e.g. the first hit.

Most of the other digitizers process data per event, i.e. one entry in the data is related to one primary particle. The ''compression'' from per-hit to per-event data is for example achieved by the :class:`~.opengate.actors.digitizers.DigitizerAdderActor`.

Most digitizers create a ROOT file as output (except :class:`~.opengate.actors.digitizers.DigitizerProjectionActor`, which outputs an image). The output can be written to disk with ``my_digitizer.root_output.write_to_disk = True``.

If your simulation contains repeated volumes, you need to decide whether you allow a digitizer to be attached to them or not. You can do that via the parameter :attr:`~.opengate.actors.digitizers.DigitizerBase.authorize_repeated_volumes`: Set this to True to work with repeated volumes, such as in PET systems. However, for SPECT heads, you may want to avoid recording hits from both heads in the same file, in which case, set the flag to False.



SimulationStatisticsActor
--------------------------

Description
~~~~~~~~~~~

The SimulationStatisticsActor actor is a very basic tool that allows counting the number of runs, events, tracks, and steps that have been created during a simulation. Most simulations should include this actor as it gives valuable information. The `stats` object contains the `counts` dictionary that contains all results.

.. code-block:: python

   # ...
   stats = sim.add_actor('SimulationStatisticsActor', 'Stats')
   stats.track_types_flag = True
   # ...

   sim.run()
   print(stats)
   print(stats.counts)

In addition, if the flag `track_types_flag` is enabled, the actor will save a dictionary structure with all types of particles that have been created during the simulation, which is available as `stats.counts.track_types`. The start and end time of the whole simulation are  available and speeds are estimated (primary per sec, track per sec, and step per sec).

- ``duration`` is the computing time of the event loop, and ``init`` the time before the first event. When statistics are merged, e.g. the outputs of several jobs, both are summed: they are then the total computing time of all jobs, and the speeds are those of one job.
- ``jobs`` is the number of simulations (jobs) merged in the statistics (1 for a simulation that is not split).
- ``timespan`` is the wall-clock time from ``start_time`` to ``stop_time`` (known to the second). For merged outputs, it goes from the first start to the last stop, so for jobs run in parallel it is much shorter than ``duration``. ``pps_timespan`` is the number of primaries per second of ``timespan``: for jobs run in parallel, the speed of the whole campaign (``pps`` is the speed of one job).
- ``sim_start_time`` and ``sim_stop_time`` are the simulated time covered (the run timing intervals); the statistics of each run contain the simulated time of that run.


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.miscactors.SimulationStatisticsActor



KillActor
---------

Description
~~~~~~~~~~~

The KillActor enables the user to "kill", i.e. to stop this particle tracking, during its first step in a defined volume where this actor is attached.
The number of killed particle can be retrieved printing the actor object.

.. code-block:: python

    kill_actor = sim.add_actor("KillActor", "KillAct")
    kill_actor.attached_to = kill_plane
    print(kill_actor)

    # Example: Kill only electrons with energy below 10 keV in the volume
    from opengate.actors.filters import GateFilterBuilder

    F = GateFilterBuilder()
    kill_actor.filter = (F.ParticleName == "e-") & (F.KineticEnergy < 10 * keV)

Refers to the `test064 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test064_kill_actor_mt.py>`_ for more details.

Reference
~~~~~~~~~
.. autoclass:: opengate.actors.miscactors.KillActor

=======

DoseActor
---------

Description
~~~~~~~~~~~

The DoseActor scores the energy deposition (edep) or absorbed dose map in a given volume. The dose map is a 3D matrix parameterized with: size (number of voxels), spacing (voxel size), and translation (according to the coordinate system of the attached volume) and rotation. By default, the matrix is centered according to the volume center. Note that this virtual scoring grid is independent of a potential geometric grid (e.g. simulation using a voxelized CT image as geometry).  The dose map may also have singleton dimensions (dose.size values with 1) reducing its effecctive dimension.

A sample code to score the energy deposition (default) is shown below. Let's assume a geometry of type box with name "waterbox" is already defined and is ``[200, 200, 200] * mm`` big. The dose actor output would now cover the entire size of the "waterbox" and has the same center.

.. code-block:: python

   dose_act_obj = sim.add_actor("DoseActor", "dose_act_obj")
   dose_act_obj.output_filename = "test008-edep.mhd"
   dose_act_obj.attached_to = "waterbox"
   dose_act_obj.size = [100, 100, 100]
   mm = gate.g4_units.mm
   dose_act_obj.spacing = [2 * mm, 2 * mm, 2 * mm]

Adding following lines

.. code-block:: python

   dose_act_obj.dose.active = True
   dose_act_obj.dose_uncertainty.active = True
   dose_act_obj.edep_uncertainty.active = True

to the dose actor object will trigger an additional image scoring the dose. The uncertainty tag will additionally provide an uncertainty image for each of the scoring quantities. Set user_output.edep.active False to disable the edep computation and only return the dose.

**Setting and Evaluating the Statistical Uncertainty Goal**

This section demonstrates how to monitor and enforce a statistical uncertainty goal during a Monte Carlo simulation, particularly in dose simulations using GATE10. It includes how to define the uncertainty criteria, how often to check it, and how to evaluate the final result based on the deposited energy distribution.

To ensure simulation efficiency, we may wish to stop early when a target uncertainty (e.g., 5%) is reached in the high-dose (high-edep) region.

.. code-block:: python

   # Target statistical uncertainty (e.g., 5%)
   unc_goal = 0.05

   # Define how "high-dose" voxels are selected:
   # first compute the mean edep of the N highest voxels,
   # then keep voxels above 70% of that reference value
   n_top_voxels = 20
   thresh_voxel_edep_for_unc_calc = 0.7

   # Planned number of primary particles or events (e.g., 100 MBq)
   n_planned = 100 * 1e6  # 100 million particles

These parameters are then passed to the dose actor:

.. code-block:: python

   dose.uncertainty_goal = unc_goal # 0.05
   dose.uncertainty_first_check_after_n_events = 0.01 * n_planned # check statistical uncertainty every 1 MBq particles
   dose.uncertainty_top_voxels_count = n_top_voxels # 20
   dose.uncertainty_voxel_edep_threshold = thresh_voxel_edep_for_unc_calc # 0.7

Uncertainty is computed only in high-deposition voxels to focus on the clinically relevant region:

.. code-block:: python

   def calculate_mean_unc(edep_arr, unc_arr, n_top_voxels=20, edep_thresh_rel=0.7):
       # Average the uncertainty values ​​over the high energy deposition areas
       flat = edep_arr.ravel()
       top_n = np.partition(flat, -n_top_voxels)[-n_top_voxels:]
       edep_mean_max = float(top_n.mean())
       mask = edep_arr > edep_mean_max * edep_thresh_rel
       unc_used = unc_arr[mask]
       unc_mean = np.mean(unc_used)

       return unc_mean

The parameter ``uncertainty_top_voxels_count`` must be greater than 0 and no larger than the number of voxels in the scoring image.

At the end of the simulation, the actual mean uncertainty and the number of events used are reported:

.. code-block:: python

   # test that final mean uncertainty satisfies the goal uncertainty
   edep_arr = np.asarray(dose.edep.image)
   unc_array = np.asarray(dose.edep_uncertainty.image)
   unc_mean = calculate_mean_unc(edep_arr, unc_array, edep_thresh_rel=thresh_voxel_edep_for_unc_calc)
   n_effective = stats.counts.events

   print(f"{unc_goal = }")
   print(f"{unc_mean = }")
   print(f"{n_planned = }")
   print(f"{n_effective = }")
   if n_effective < n_planned: print("Simulation ended early.")

This can help determine if the simulation converged early due to meeting the uncertainty goal.

Like any image, the output dose map will have an origin, spacing and orientation. By default, it will consider the coordinate system of the volume it is attached to, so at the center of the image volume. The user can manually change the output origin using the option `output_origin` of the DoseActor. Alternatively, if the option `img_coord_system` is set to `True`, the final output origin will be automatically computed from the image the DoseActor is attached to. This option calls the function `get_origin_wrt_images_g4_position` to compute the origin.

.. image:: ../figures/image_coord_system.png

Several tests depict the usage of DoseActor: test008, test009, test021, test035, etc.
The following would translate and rotate the scored image:

.. code-block:: python

   from scipy.spatial.transform import Rotation
   mm = gate.g4_units.mm
   dose_act_obj.translation = [2 * mm, 3 * mm, -2 * mm]
   dose_act_obj.rotation = Rotation.from_euler("y", 90, degrees=True).as_matrix()

In this example a uniform scoring object was created for simplicity. To test trans- and rotations, non-uniform sized and spaced voxelized image are highly encouraged.

The DoseActor has the following output:

- :attr:`~.opengate.actors.doseactors.DoseActor.edep`
- :attr:`~.opengate.actors.doseactors.DoseActor.edep_uncertainty`
- :attr:`~.opengate.actors.doseactors.DoseActor.dose`
- :attr:`~.opengate.actors.doseactors.DoseActor.dose_uncertainty`
- :attr:`~.opengate.actors.doseactors.DoseActor.counts`
- :attr:`~.opengate.actors.doseactors.DoseActor.density`

Note: to report dose and uncertainty in radiation therapy, please refer to TG-268 report : https://aapm.onlinelibrary.wiley.com/doi/10.1002/mp.12702

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.DoseActor

.. autoproperty:: opengate.actors.doseactors.DoseActor.edep
.. autoproperty:: opengate.actors.doseactors.DoseActor.edep_uncertainty
.. autoproperty:: opengate.actors.doseactors.DoseActor.dose
.. autoproperty:: opengate.actors.doseactors.DoseActor.dose_uncertainty
.. autoproperty:: opengate.actors.doseactors.DoseActor.counts
.. autoproperty:: opengate.actors.doseactors.DoseActor.density


LETActor
--------

Description
~~~~~~~~~~~

The LET Actor scores the fluence- (also referred to as track-) or dose averaged LET within a volume using a voxelizing parametrization identical to the Dose Actor. Hence, see the Dose Actor documentation for spatial commands like image resolution, origin etc. - the same commands apply for the LET Actor.

.. note:: In most use cases of LET in literature, only a subset of particles is considered for the calculation of averaged LET, e.g. in proton radiotherapy, where often only protons are considered. Therefore, the LET actor often goes along with a particle filter. See `test050 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test050_let_actor_letd_mt.py>`_ as an example.

.. note:: Refer to test050 for a current example.


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.LETActor

REActor
--------

Description
~~~~~~~~~~~

The REActor scores the dose-averaged relative effectiveness (RE) map within a given volume, according to `Herrmann et al., 2011 <https://pubmed.ncbi.nlm.nih.gov/21626919/>`_. Spatial options are identical to those of :class:`~.opengate.actors.doseactors.DoseActor`.


.. note:: Refer to `test087_beam_quality_actor_re <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test087_beam_quality_actor_re.py>`_ for a current example.

The actor reads a lookup table of RE values as a function of particle and kinetic energy, by `lookup_table_path`. The kinetic energy can be in the unit of either MeV/u or MeV, while remaining consistent with `energy_per_nucleon` option.

.. note:: Particle species with atomic number from 1 to 10 are supported.

The actor has the following outputs:

- :attr:`~.opengate.actors.doseactors.REActor.RE_mix`


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.REActor
.. autoproperty:: opengate.actors.doseactors.REActor.RE_mix


RBEActor
--------

Description
~~~~~~~~~~~

The RBEActor scores the relative biological effectiveness (RBE) map within a given volume. Spatial options are identical to those of :class:`~.opengate.actors.doseactors.DoseActor`. The available values for the `model` option are: `mMKM`, `LEM1lda`.

- **mMKM**: The implementation of modified microdosimetric kinetic model (mMKM) was based on `Inaniwa et al., 2010 <https://doi.org/10.1088/0031-9155/55/22/008>`_. The actor reads a lookup table of saturation-corrected dose-averaged specific energy (z*_1D) values by `lookup_table_path`.

- **LEM1lda**: The implementation of local effect model I with low dose approximation (LEM1lda) was based on `Krämer and Scholz, 2006 <https://doi.org/10.1088/0031-9155/51/8/001>`_. The actor reads a lookup table of initial slope (alpha_z) values by `lookup_table_path`.

The format requirement of the lookup table is identical to that in :class:`~.opengate.actors.doseactors.REActor`. By default, the actor uses the radiosensitivity parameters of aerobic `HSG` cells. In order to calculate RBE using the radiosentivity parameters of `Chordoma`, the user should specify by the `cell_type` option.

+----------------------+-----------+-----------+
| Available cell types | alpha_ref | beta_ref  |
+======================+===========+===========+
| HSG                  | 0.764     | 0.0615    |
+----------------------+-----------+-----------+
| Chordoma             | 0.1       | 0.05      |
+----------------------+-----------+-----------+

The actor has the following outputs:

- :attr:`~.opengate.actors.doseactors.RBEActor.rbe` (if `write_RBE_dose_image` is set to `True`, which is the default setting)
- :attr:`~.opengate.actors.doseactors.RBEActor.rbe_dose` (if `write_RBE_dose_image` is set to `True`, which is the default setting)
- :attr:`~.opengate.actors.doseactors.RBEActor.alpha_mix`
- :attr:`~.opengate.actors.doseactors.RBEActor.beta_mix` (if `model` is set to `LEM1lda`)

The user can refer to `test087_beam_quality_actor_rbe_mMKM <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test087_beam_quality_actor_rbe_mMKM_mt.py>`_ for an example. The test case simulates the central RBE profile (shown in the following figure) and alpha_mix profile of a quasi-monoenergetic carbon ion beam in water, using the `mMKM` model and z*_1D lookup table generated with SURVIVAL (`Manganaro et al., 2018 <https://doi.org/10.1088/1361-6560/aab697>`_). The "reference" RBE profile was simulated using the same configurations, but better statistics (1e5 primaries). The "filter" :attr:`~.opengate.actors.doseactors.DoseActor.edep` profile is shown in arbituary unit to indicate the Bragg peak position, up to which the evaluation is conducted.

.. image:: ../figures/test087-RBE_rbe_test.png

.. note:: This test case serves as a reference and does not prescribe specific choices or computations of lookup tables. A publication on the validation of :class:`~.opengate.actors.doseactors.RBEActor` is planned.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.RBEActor
.. autoproperty:: opengate.actors.doseactors.RBEActor.rbe
.. autoproperty:: opengate.actors.doseactors.RBEActor.rbe_dose
.. autoproperty:: opengate.actors.doseactors.RBEActor.alpha_mix
.. autoproperty:: opengate.actors.doseactors.RBEActor.beta_mix

FluenceActor
------------

Description
~~~~~~~~~~~

This actor scores the particle fluence on a voxel grid. It counts the particles entering the volume to which it is attached, in the voxel of the grid where they enter: it records either the counts or the kinetic energy of the incoming particle. It is mostly used with a thin volume (a plane), to score the fluence through this plane. A particle created inside the attached volume is not counted. A boundary between two parts of the attached volume (voxels of an ImageVolume, daughter volumes) is not an entry, as for the "entering" option of the PhaseSpaceActor (Figure 1). A basic example of its usage is provided below:

.. code-block:: python

    fluence_actor = sim.add_actor("FluenceActor", "fluence_actor")
    fluence_actor.counts_uncertainty.active = True
    fluence_actor.counts_squared.active = True
    fluence_actor.energy.active = True
    fluence_actor.energy_uncertainty.active = True
    fluence_actor.energy_squared.active = True
    fluence_actor.output_filename = "test099.mhd"
    fluence_actor.attached_to = fluence_plane
    fluence_actor.size = [10, 10, 1]
    ts = [10 * cm, 10 * cm, 1 * nm]
    fluence_actor.spacing = [x / y for x, y in zip(ts, fluence_actor.size)]
    fluence_actor.hit_type = "random"


In addition, it is possible to generate separate fluence maps resolving the particle's tracking state and underlying physics processes (`primaries`, `secondaries`, `compton`, and `rayleigh`). These maps are created as follows: particles originating directly from the source without interacting are recorded as `primaries`, while all others are recorded as `secondaries`. Furthermore, if the incoming particle is a gamma photon and its last interaction was either Compton or Rayleigh scattering, the counts (and optionally the photon energy) are also recorded in the corresponding scattering-process maps. At present, pair production is not yet included as a recordable process. This actor is also compatible with the FreeFlightAngularAcceptance variance reduction technique. To enable the recording of these additional maps, simply set the following boolean to True:

.. code-block:: python

    fluence_actor.score_by_process = True

The activation of the squared counts (and energies) and their associated uncertainty maps is handled automatically, according to the global settings defined by the user for counts and energy scoring.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.FluenceActor


DepositedChargeActor
--------------------

Description
~~~~~~~~~~~

The DepositedChargeActor accumulates the net electric charge deposited in a volume during a simulation. The result is expressed in elementary-charge units (Geant4's ``eplus``).

Charge is counted at track endpoints: when a charged track is *born* inside the attached volume, its charge is subtracted from the running total; when a charged track *dies* inside the volume, its charge is added. This counting method is robust with respect to nested geometries and to particles whose tracks end mid-volume from range cuts or in-flight interactions. Each contribution is weighted by the track weight, so totals remain correct under biasing or weighted sources.

Two quantities are accumulated in parallel:

  - ``deposited_nominal_charge``: uses the PDG charge from ``G4ParticleDefinition::GetPDGCharge``.
  - ``deposited_dynamic_charge``: uses the effective charge from ``G4DynamicParticle::GetCharge``, which accounts for the ionisation state of heavy ions.

For leptons and ordinary protons the two are identical. They diverge only when a track's effective charge differs from its nominal charge, e.g. for partially-stripped ions.

.. code-block:: python

    target = sim.add_volume("Box", "target")
    target.size = [5 * cm, 5 * cm, 5 * cm]
    target.material = "G4_WATER"

    charge = sim.add_actor("DepositedChargeActor", "charge")
    charge.attached_to = target.name

    sim.run()
    print(charge)
    data = charge.user_output.charge.merged_data
    print(f"nominal: {data.deposited_nominal_charge} e")
    print(f"dynamic: {data.deposited_dynamic_charge} e")


Refer to the test files
`test099_deposited_charge_actor*.py <https://github.com/OpenGATE/opengate/tree/master/opengate/tests/src/actors>`_
for examples covering stopping electrons, stopping positrons, neutral beams, traversal geometries, nested volumes, and multithreaded simulations.

.. note::

   Nested geometries are treated as a partition of space: the charge scored in a mother volume does **not** include the contribution from its daughters. To score the daughter region, attach a second ``DepositedChargeActor`` to the daughter, so that the totals from both actors add up to the charge deposited in the mother's full geometric extent.

.. note::

   For repeated volume placements, the actor will score the total charge deposited across all instances of the volume.

Statistical uncertainty
~~~~~~~~~~~~~~~~~~~~~~~~~

The actor also provides a history-by-history estimate of the uncertainty on the deposited charge.

After the simulation, the statistics are exposed on the actor's output object (``charge.user_output.charge``) as two dictionaries, ``nominal_charge_statistics`` and ``dynamic_charge_statistics``, one for each accumulated quantity. Each contains:

  - ``mean``: mean net deposited charge per event, ``Sum x / N``.
  - ``std``: sample standard deviation of the per-event charge (Bessel-corrected).
  - ``sem``: standard error of the mean, ``std / sqrt(N)``.
  - ``total``: total net charge, ``Sum x`` (identical to ``merged_data.deposited_nominal_charge`` / ``merged_data.deposited_dynamic_charge``).
  - ``total_uncertainty``: absolute uncertainty on ``total``, i.e. the standard deviation of the sum, ``sqrt(N) * std = N * sem``.
  - ``relative_uncertainty``: ``total_uncertainty / |total|``.

.. code-block:: python

    charge = sim.add_actor("DepositedChargeActor", "charge")
    charge.attached_to = target.name

    sim.run()

    stats = charge.user_output.charge.nominal_charge_statistics
    print(f"total charge: {stats['total']} +/- {stats['total_uncertainty']} e")
    print(f"relative uncertainty: {stats['relative_uncertainty']:.3%}")

The test ``test099_deposited_charge_actor_uncertainty.py`` cross-checks it against an explicit batch method.

The results of the actor evaluation are held in the actor's ``user_output`` attribute, under the ``charge`` key. The raw totals are in ``charge.user_output.charge.merged_data`` and the statistics are the ``nominal_charge_statistics`` / ``dynamic_charge_statistics`` properties of the same output object. The output can optionally be written to disk as JSON by setting an output filename:

.. code-block:: python

    charge.output_filename = "deposited_charge.json"  # written to the simulation output_dir


Multiple runs
~~~~~~~~~~~~~

If the simulation has several runs, the charge is scored independently for each run and, by default, accumulated into a single merged result covering all runs. The events of all runs are pooled into one set of moments, so ``merged_data`` and the ``nominal_charge_statistics`` / ``dynamic_charge_statistics`` properties always describe the whole simulation.

You can keep the statistics of each individual run by setting ``keep_data_per_run = True``:

.. code-block:: python

    charge.user_output.charge.keep_data_per_run = True

    sim.run()

    out = charge.user_output.charge
    merged = out.get_data(which="merged")          # accumulated over all runs
    run0 = out.get_data(which=0)                    # statistics of run 0
    stats_run0 = out.charge_statistics("nominal", which=0)

The per-run raw moments are accessible using ``get_data(which=run_index)`` and the corresponding history-by-history statistics with ``charge_statistics(kind, which=run_index)``. When the output is written to disk, the merged result is written to the base filename and each kept run to a ``..._run<N>`` file.


Reference
~~~~~~~~~
.. autoclass:: opengate.actors.miscactors.DepositedChargeActor



TLEDoseActor
------------

Description
~~~~~~~~~~~

This is a variant of the normal :class:`~.opengate.actors.doseactors.DoseActor`
which scores dose due to low-energy gammas through a Track Length Estimator
(TLE) formulation. Most options and outputs are identical to those of the
:class:`~.opengate.actors.doseactors.DoseActor`.

It is based on the work of `Baldacci et al., 2014 <https://doi.org/10.1016/j.zemedi.2014.04.001>`_.
It is designed to model a photon population instead of treating each photon as
an isolated stochastic energy-deposition event. This enables efficient and
accurate dose calculation by allowing a single photon track to contribute dose
continuously along its path.

**How It Works**
During a step, where a typical photon would interact and deposit its energy
stochastically, a TLE photon deposits dose based on the material's mass
energy-absorption coefficient (``mu_en``) and the step length. This implies a
local dose deposition at the voxel scale, even though secondary electrons are
emitted. The actor does not replace Geant4 tracking; it changes how dose is
scored for tracks that enter the TLE mode.

Since the database does not take into account the radiative part during the TLE
energy-deposition calculation, this method is applied to all photons, whether
originating from the primary source or from secondary radiative processes. This
approach offers a computationally efficient alternative to traditional dose
calculation methods.

**Energy Threshold Option**
A key feature of the TLE actor is the ability to activate or deactivate the TLE
mechanism according to user-defined criteria:

- no threshold
- photon energy threshold
- maximum-range threshold
- average-range threshold

This provides flexibility in simulations, allowing users to tailor the
behavior of the TLE actor to the energy ranges and materials of interest.

Here is a classical way to use the TLEDoseActor:

.. code-block:: python

   tle_dose_actor = sim.add_actor("TLEDoseActor", "tle_dose_actor")
   tle_dose_actor.output_filename = "my_output.mhd"
   tle_dose_actor.attached_to = irradiated_volume.name
   tle_dose_actor.dose.active = True
   tle_dose_actor.dose_uncertainty.active = True
   tle_dose_actor.size = [200, 200, 200]
   tle_dose_actor.spacing = [x / y for x, y in zip(irradiated_volume.size, tle_dose_actor.size)]
   tle_dose_actor.tle_threshold_type = "max range"
   tle_dose_actor.tle_threshold = 10 * mm
   tle_dose_actor.database = "EPDL"

Refer to the ``test081_tle_*`` tests in ``opengate/tests/src/actors`` for
more details.

The TLE deposit of a photon step is split among all the dose voxels crossed by
the step, in proportion to the length of the step in each voxel
(``split_step_in_voxels = True``, the default). It is exact for a photon step
(the energy, the attenuation coefficient and the density are the same along
the step) and the total deposited energy does not change; ``hit_type`` is not
used for these steps. The steps can be longer than the dose voxels when the
dose grid is finer than the image voxels, or not aligned with them, and with
the regular navigation of the image volumes (see
:ref:`image-volume-voxel-navigation`), where one step crosses all the
consecutive voxels of the same material. With

.. code:: python

   tle_dose_actor.split_step_in_voxels = False

the whole deposit of a step goes to one voxel, chosen with ``hit_type``
(``"random"``: a random point of the step). It is unbiased but adds variance
when the steps are long, and ``"middle"``, ``"pre"`` or ``"post"`` are then
biased. With the split, the dose with the regular navigation is the same as
with the nested navigation, with fewer steps
(test157). Only the TLE photon steps are split, not the other particles.

.. seealso::

   For an application combining ``TLEDoseActor`` with particle splitting for fast internal dosimetry and dose rate calculation, see :ref:`dose_rate_vrt_label`.


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.doseactors.TLEDoseActor


VoxelDepositActor
-----------------

This is a common base class used by the actors that scored quantities deposited on voxel grid like the :class:`~.opengate.actors.doseactors.DoseActor`, :class:`~.opengate.actors.doseactors.LETActor`, :class:`~.opengate.actors.doseactors.FluenceActor`, :class:`~.opengate.actors.doseactors.TLEDoseActor`.

.. important:: You cannot use this actor directly in your simulation.


PhaseSpaceActor
---------------

Description
~~~~~~~~~~~

A PhaseSpaceActor stores any set of particles reaching a given volume during the simulation. The list of attributes that are kept for each stored particle can be specified by the user.

.. code-block:: python

   phsp = sim.add_actor("PhaseSpaceActor", "PhaseSpace")
   phsp.attached_to = plane.name
   phsp.attributes = [
       "KineticEnergy",
       "Weight",
       "PostPosition",
       "PrePosition",
       "ParticleName",
       "PreDirection",
       "PostDirection",
       "TimeFromBeginOfEvent",
       "GlobalTime",
       "LocalTime",
       "EventPosition",
   ]
   phsp.output_filename = "test019_hits.root"
   # Create a filter for gammas only
   from opengate.actors.filters import GateFilterBuilder

   F = GateFilterBuilder()
   phsp.filter = F.ParticleName == "gamma"

In this example, the PhaseSpaceActor will store all particles reaching the given plane. For each particle, some information will be stored, as shown in the attributes array: energy, position, name, time, etc. The list of available attribute names can be found in the file: `GateDigiAttributeList.cpp <https://github.com/OpenGATE/opengate/blob/master/core/opengate_core/opengate_lib/digitizer/GateDigiAttributeList.cpp>`_.

The output is a ROOT file that contains a tree. It can be analyzed, for example, with `uproot`.

By default, the PhaseSpaceActor stores information about particles entering the volume. This behavior can be modified by the following options:

.. code-block:: python

   phsp.steps_to_store = "entering"  # this is the default
   phsp.steps_to_store = "entering exiting first"  # other options (combined)
   phsp.steps_to_store = "all"   # all steps (including secondary particles)

If ``steps_to_store`` includes ``"exiting"`` and ``attached_to`` contains multiple volumes, the actor resolves the exit condition independently for each attached physical volume. This allows repeated volumes and attached volumes with different mothers to be handled consistently.

The option “first” stores the first step of each particle in the volume to which the actor is attached: when it enters the volume for the first time, or when it is created inside the volume. The variables to be used are the PrePosition, PreDirection, etc.

The option “entering” stores the particle information whenever it enters the volume to which the actor is attached, from the surrounding environment (world, another volume). The variables to be used are the PrePosition, PreDirection, etc. A boundary between two parts of the attached volume (e.g. two voxels of an ImageVolume, or a daughter volume) is not an entry, and a particle created inside the volume does not enter it. If a particle enters the volume only once, its information is stored only once: the option entering is then equal to the option first, for this particle. If a particle leaves the volume and comes back, each entry is stored. For optical photons, a reflection on the surface of the volume counts as an exit followed by an entry: all reflections are stored. The steps rejected by the filter of the actor are not stored, but they are still used to know if the particle is inside the volume.

The option “exiting” stores the particle information whenever, starting from within the volume, it is at the boundary between the volume to which the actor is attached and the surrounding environment (world, another volume). The variables to be used are the PostPosition, PostDirection, etc. A particle exits the volume when the post-step point is no longer inside this copy of the volume, also when it leaves from a daughter volume (e.g. a voxel of an ImageVolume, with regular or nested navigation) or goes directly into a neighbouring volume. If the actor is attached to the world, "exiting" means leaving the world (world boundary).

.. image:: ../figures/phsp_steps_to_store.png
   :target: ../_images/phsp_steps_to_store.png
   :alt: Steps stored by the PhaseSpaceActor (click to enlarge)

**Figure 1.** Steps stored by the PhaseSpaceActor with ``steps_to_store`` = "entering", "exiting" and "first", in seven cases (a–g). A boundary between two parts of the attached volume (voxels in c, a daughter in d) is neither an entry nor an exit. Click on the figure to enlarge it.

The option “all” stores the particle information for every step in the volume, including secondary particles generated in the volume. If you want to track all steps for both primary and secondary particles, use this option.

When using local coordinates such as ``PrePositionLocal`` or ``PostPositionLocal`` with multiple ``attached_to`` volumes, each stored position is expressed in the local frame of the volume touched by that step. To interpret these entries afterwards, it is useful to also store a volume-identifying attribute such as ``PreStepUniqueVolumeID`` or ``PostStepUniqueVolumeID``. For simpler cases, ``TrackVolumeName`` together with ``PreStepVolumeCopyNo`` or ``PostStepVolumeCopyNo`` can also help distinguish the contributing volumes. If uniquely meaningful local coordinates are important for the analysis, it is often simpler to attach one ``PhaseSpaceActor`` per volume rather than combining several ``attached_to`` volumes in the same actor.


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.PhaseSpaceActor



DigitizerHitsCollectionActor
----------------------------

The :class:`~.opengate.actors.digitizers.DigitizerHitsCollectionActor` collects hits occurring in a given volume (or its daughter volumes). Every time a step occurs in the volume, a list of attributes is recorded. The list of attributes is defined by the user:

.. code-block:: python

   hc = sim.add_actor('DigitizerHitsCollectionActor', 'Hits')
   hc.attached_to = ['crystal1', 'crystal2']
   hc.output_filename = 'test_hits.root'
   hc.attributes = ['TotalEnergyDeposit', 'KineticEnergy', 'PostPosition',
                    'CreatorProcess', 'GlobalTime', 'VolumeName', 'RunID', 'ThreadID', 'TrackID']

In this example, the actor is attached to (attached_to option) several volumes (crystal1 and crystal2 ) but most of the time, one single volume is sufficient. This volume is important: every time an interaction (a step) is occurring in this volume, a hit will be created. The list of attributes is defined with the given array of attribute names. The names of the attributes are as close as possible to the Geant4 terminology. They can be of a few types: 3 (ThreeVector), D (double), S (string), I (int), U (unique volume ID, see DigitizerAdderActor section). The list of available attributes is defined in the file `GateDigiAttributeList.cpp` and can be printed with:

.. code-block:: python

   import opengate_core as gate_core
   am = gate_core.GateDigiAttributeManager.GetInstance()
   print(am.GetAvailableDigiAttributeNames())

By default, a hit is created only for the steps with a non-zero energy deposit (``TotalEnergyDeposit > 0``); with ``hc.keep_zero_edep = True``, all the steps are recorded. Some hits have ``ProcessDefinedStep = Transportation``: the step was limited by a volume boundary (for example when an electron leaves the crystal, or goes from one pixel to the next one), and the energy deposit is the energy lost by the charged particle along this step (continuous ionisation). These are real energy deposits and they are kept. Some of them can be extremely small (e.g. 1e-20 keV, numerical residuals of very short steps at the boundary); they have no effect once the hits are summed into singles (DigitizerAdderActor). If needed, they can be removed during the analysis with a threshold on ``TotalEnergyDeposit`` (a cut on the process would also remove real deposits).

.. warning:: KineticEnergy, Position and Direction are available for PreStep and for PostStep, and there is a “default” version corresponding to the legacy Gate (9.X).

+------------------+-------------------+---------------------+
| Pre version      | Post version      | default version     |
+==================+===================+=====================+
| PreKineticEnergy | PostKineticEnergy | KineticEnergy (Pre) |
+------------------+-------------------+---------------------+
| PrePosition      | PostPosition      | Position (Post)     |
+------------------+-------------------+---------------------+
| PreDirection     | PostDirection     | Direction (Post)    |
+------------------+-------------------+---------------------+

Attribute correspondence with Gate 9.X for Hits and Singles:

+----------------------------+---------------------------------------+
| Gate 9.X                   | Gate 10                               |
+============================+=======================================+
| edep or energy             | TotalEnergyDeposit                    |
+----------------------------+---------------------------------------+
| posX/Y/Z or globalPosX/Y/Z | PostPosition_X/Y/Z or Position_X/Y/Z  |
+----------------------------+---------------------------------------+
| time                       | GlobalTime                            |
+----------------------------+---------------------------------------+
| PDGEncoding                | PDGCode                               |
+----------------------------+---------------------------------------+
| parentID                   | ParentID                              |
+----------------------------+---------------------------------------+
| momDirX/Y/Z                | PostDirection_X/Y/Z                   |
+----------------------------+---------------------------------------+
| localPosX/Y/Z              | PostPositionLocal_X/Y/Z               |
+----------------------------+---------------------------------------+
| runID                      | RunID                                 |
+----------------------------+---------------------------------------+
| stepLength                 | StepLength                            |
+----------------------------+---------------------------------------+
| processName                | TrackCreatorProcess                   |
+----------------------------+---------------------------------------+
| trackID                    | TrackID                               |
+----------------------------+---------------------------------------+
| trackLength                | TrackLength                           |
+----------------------------+---------------------------------------+

At the end of the simulation, the list of hits can be written as a root file and/or used by subsequent digitizer modules (see next sections). The Root output is optional, if the output name is None nothing will be written. Note that, like in Gate, every hit with zero deposited energy is ignored. If you need them, you should probably use a PhaseSpaceActor. Several tests using DigitizerHitsCollectionActor are proposed: test025, test028, test035, etc.

The actors used to convert some `hits` to one `digi` are `DigitizerHitsAdderActor` and `DigitizerReadoutActor` (see next sections).

.. image:: ../figures/digitizer_adder_readout.png

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerHitsCollectionActor

.. note::
    The ``ProcessDefinedStepInVolumeAttribute`` "hidden actor" was recently (May 2026) replaced by the ``auxiliary`` actor.
    These docs will get corresponding updates soon.

ProcessDefinedStepInVolumeAttributeLegacy
-----------------------------------------

Description
~~~~~~~~~~~

This is a helper class used to define a custom attribute for hits-related actors (such as :class:`~.opengate.actors.digitizers.PhaseSpaceActor` or :class:`~.opengate.actors.digitizers.DigitizerHitsCollectionActor`).

It creates a new integer attribute that **counts** the number of times a particle has undergone a specific physics process (e.g. Compton, Rayleigh) within a specific volume.

* **Value:** The attribute contains the cumulative number of interactions of the defined type that the track has experienced in the volume up to the current step.

This is useful for analyzing particle history, for example, to determine how many times a detected photon has scattered in a collimator or patient.

Usage
~~~~~

To use it, you must instantiate the class with the simulation object, the process name (as defined in Geant4), and the volume name. The instance provides a ``.name`` property that must be added to the actor's attribute list.

.. code-block:: python

   from opengate.actors.digitizers import ProcessDefinedStepInVolumeAttributeLegacy

   # 1. Define the custom attributes
   # Count "compt" (Compton scattering) interactions in volume "Waterbox1"
   att_compt = ProcessDefinedStepInVolumeAttributeLegacy(sim, "compt", "Waterbox1")

   # Count "Rayl" (Rayleigh scattering) interactions in volume "world"
   att_rayl = ProcessDefinedStepInVolumeAttributeLegacy(sim, "Rayl", "world")

   # 2. Create the actor (e.g. PhaseSpace)
   phsp = sim.add_actor("PhaseSpaceActor", "PhaseSpace")
   phsp.attached_to = "Detector"

   # 3. Add the custom attributes to the list
   phsp.attributes = [
       "KineticEnergy",
       "PrePosition",
       "EventID",
       att_compt.name,  # Add the custom counter here
       att_rayl.name
   ]

Filtering
~~~~~~~~~

Once defined, this custom attribute behaves like any other standard attribute (e.g. ``KineticEnergy``). This means you can use it in a filter to select specific particles.

.. code-block:: python

   # Create a filter using the custom attribute name
   # Example: Keep only particles that have undergone at least one Compton scatter in the waterbox
   from opengate.actors.filters import GateFilterBuilder

   F = GateFilterBuilder()
   phsp.filter = F(att_compt.name) > 0

.. note::
   * **Process Name:** Must match the internal Geant4 process name (e.g., ``compt``, ``phot``, ``Rayl``, ``eBrem``).
   * **Volume Name:** Must be the name of a volume existing in the simulation.

..
    Reference
    ~~~~~~~~~

..
    .. autoclass:: opengate.actors.digitizers.ProcessDefinedStepInVolumeAttributeLegacy

DigitizerAdderActor
-----------------------

Description
~~~~~~~~~~~

This actor groups the hits per different volumes according to the option `group_volume` (by default, this is the deeper volume that contains the hit). Only the depth of the `group_volume` in the volume tree is used: each hit goes to the volume (copy) at this depth among its own volume and its mothers. One name is thus enough for all the volumes at the same depth. For volumes at different depths (e.g. two types of crystals in different structures), give a list of names: each hit goes to the deepest volume of the list among its own volume and its mothers, and a hit inside none of them stops the simulation with an error. All hits occurring in the same event in the same volume are gathered into one single digi according to one of two available policies:

- **EnergyWeightedCentroidPosition**:
  - The final energy (`TotalEnergyDeposit`) is the sum of all deposited energy.
  - The position (`PostPosition`) is the energy-weighted centroid position.
  - The time (`GlobalTime`) is the time of the earliest hit.

- **EnergyWinnerPosition**:
  - The final energy (`TotalEnergyDeposit`) is the sum of all deposited energy.
  - The position (`PostPosition`) is the position of the hit with the largest deposited energy.
  - The time (`GlobalTime`) is the time of the earliest hit.

All the other attributes of the single are copied from one of its hits: the hit with the largest deposited energy for `EnergyWinnerPosition`, the last stored hit for `EnergyWeightedCentroidPosition`. The option `attribute_policies` selects another hit for some attributes:

- `max`, `min`: the hit with the largest or smallest value of this attribute (numeric attributes only)
- `first`, `last`: the earliest or latest hit (`GlobalTime`)
- `energy_winner`: the hit with the largest deposited energy

.. code-block:: python

   # number of Compton in the phantom: value when the photon first reaches the crystal
   # number of Compton in the head: largest value among the hits
   sc.attribute_policies = {"n_compt_phantom": "first", "n_compt_head": "max"}

.. code-block:: python

   sc = sim.add_actor("DigitizerAdderActor", "Singles")
   sc.output_filename = 'test_hits.root'
   sc.input_digi_collection = "Hits"
   sc.policy = "EnergyWeightedCentroidPosition"
   # sc.policy = "EnergyWinnerPosition"
   sc.group_volume = crystal.name

Hits with different weights are never added together (variance reduction methods). With the option `group_by_attribute` (the name of an int attribute of the hits), the hits of an event are also grouped by the value of this attribute. It is used with a splitting (:class:`~.opengate.actors.biasingactors.VolumeEntrySplittingActor`): the copies of one particle in one volume have the same weight, and must be processed as separate histories, not added together (see the :class:`~.opengate.auxiliary_attributes.SplitCopyIDAttribute`).

.. code-block:: python

   sc.group_by_attribute = "copy_id"

.. note:: This actor is only triggered at the end of an event, so the `attached_to` volume has no effect. Examples are available in `test 037 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/>`_ .

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerAdderActor

DigitizerReadoutActor
---------------------

Description
~~~~~~~~~~~

This actor is similar to the :class:`~.opengate.actors.digitizers.DigitizerAdderActor`, with one additional option: the resulting positions of the digi are set at the center of the defined volumes (discretized). The option :attr:`~.opengate.actors.digitizers.DigitizerReadoutActor.discretize_volume` indicates the volume name where the discrete position will be taken (e.g. the crystal): the single is at the centre of the copy of this volume that contains its position.

All the hits must be inside the discretize volume (one of its copies), or the simulation stops with an error. For crystals at different depths in the volume tree, give a list of names, e.g. `sc.discretize_volume = ["crystal", "lid_crystal"]`, and, if needed, a list for `group_volume` too.

With the `EnergyWeightedCentroidPosition` policy, and a `group_volume` that contains several crystals, the centroid may fall outside any crystal (in the gap between two crystals). The single then goes to the nearest crystal among those that received energy, as a crystal look-up table does for a block detector. The number of these singles is in `number_of_snapped_singles` after the simulation.

Figure 2 shows both options as lists, for crystals at two depths in the volume tree. The hits of one event in one structure (the head, or the holder of the lid) form one single. Its energy-weighted centroid goes to the centre of the crystal that contains it (solid arrows), or, when it falls in a gap, to the nearest crystal among those that received energy (dashed arrows).

.. image:: ../figures/digitizer_volume_lists.png
   :target: ../_images/digitizer_volume_lists.png
   :alt: DigitizerReadoutActor with group_volume and discretize_volume as lists (click to enlarge)

**Figure 2.** DigitizerReadoutActor with ``group_volume = ["head", "holder"]`` and ``discretize_volume = ["crystal", "lidcrystal"]``, ``EnergyWeightedCentroidPosition`` policy, 511 keV photons from the centre (geometry of test170). (a) Side view: the crystals of the head are at depth 2, those of the lid at depth 3. (b, c) Top views of the head and the lid, with a few events: hits, energy-weighted centroid, and final position of the single. Click on the figure to enlarge it.

.. code-block:: python

   sc = sim.add_actor("DigitizerReadoutActor", "Singles")
   sc.input_digi_collection = "Hits"
   sc.group_volume = stack.name
   sc.discretize_volume = crystal.name
   sc.policy = "EnergyWeightedCentroidPosition"

Examples are available in test 037 and `test170 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test170_readout_discretize_volume.py>`_.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerReadoutActor


DigitizerChargeInductionActor
----------------------------

Description
~~~~~~~~~~~

Charge induction and readout by pixel, for a semiconductor crystal with a pixelated anode (e.g. CZT, CdTe). The input is a hits collection; the output has one digi per (event, crystal, pixel). One event can therefore give several digi (several pixels above the threshold).

The crystal is the volume the actor is attached to (a box). The pixel grid lies in its local XY plane. Two ways to define it:

- monolithic crystal: :attr:`number_of_pixels` x :attr:`pixel_size`, centred on the origin of the crystal. The pixel of a hit is computed from its local position. The crystal can be a single box (faster, and production cuts can be set on it). This is the recommended model of a real CZT detector (one crystal, pixelated electrodes).
- pixelated crystal: :attr:`pixel_volume` is a repeated volume, daughter of the crystal (a ``RepeatParametrisedVolume``, the volume it repeats, or a volume with several translations). The grid (pitch, number of pixels, centre) is read from the positions of the copies, which must form a full regular grid. The pixel of a hit is the copy number of the pixel volume it is in (exact, also for steps that end on the face between two pixels); hits that are not in a pixel volume are ignored.

With the same parameters, both give the same results within the statistics (the extra volume boundaries only change the tracking slightly, see study 022j of the Veriton model).

For each hit of energy :math:`E` at depth :math:`z` (distance to the cathode, see :attr:`cathode_side`), and for the pixel of the hit and, with ``neighbours = 1``, the 8 pixels around it:

.. math::

   S_{pixel} \mathrel{+}= E \, \eta(z, \Delta x, \Delta y)

where :math:`(\Delta x, \Delta y)` is the position of the hit relative to the centre of the pixel and :math:`\eta` is one of two 3D tables, ``eta_own`` (the pixel of the hit) or ``eta_neighbour`` (the other pixels, can be negative), read with trilinear interpolation. Two tables are needed because the weighting potential jumps at the edge of a pad on the anode plane. The signal is then multiplied by :attr:`gain`; signals below :attr:`signal_threshold` (and negative signals) are dropped.

The pads can be smaller than the pitch (:attr:`pad_size`, gaps between the pads): the weighting potential is computed for the smaller pads; the electrons are still collected by the pad of the pixel they drift in (the field steers them to the pad), so no charge is lost in the gaps.

By default the tables are computed at the start of the simulation (about 1.5 s, cached and shared by actors with the same parameters) from the weighting potential of one pad (Shockley-Ramo), the mean drift paths of the electrons (:attr:`electron_mean_path`, infinite: no trapping) and of the holes (:attr:`hole_mean_path`, 0: the holes do not move), and the sigma of a Gaussian charge cloud (:attr:`charge_cloud_sigma`). The charge cloud term is separable and is given to the actor as three fine 1D tables (share of the cloud on the pad along x and y, share of the electrons that reach the anode along z): the actor adds ``(cloud_x(dx) cloud_y(dy) - own) cloud_z(z)`` to the interpolated value (``own``: 1 for the pixel of the hit, 0 for the neighbours), since the 3D grid cannot resolve the edge of the pad for a cloud of ~0.1 mm. With the default values, ``eta_own = 1 - phi`` and ``eta_neighbour = -phi`` (``phi``: weighting potential of the pixel at the hit position). See :mod:`opengate.actors.chargeinduction`. The tables can also be given by the user (:attr:`tables`: a dict or a ``.npz`` file with the keys ``z``, ``x``, ``y``, ``eta_own``, ``eta_neighbour``). With ``tables = "unit"`` and ``neighbours = 0``, the actor is a plain readout by pixel (sum of the deposits per pixel).

Output attributes: ``TotalEnergyDeposit`` (the signal), ``PostPosition`` (centre of the pixel, global), ``PostPositionLocal`` (centre of the pixel, local, z = 0), ``PixelIndexX``, ``PixelIndexY``, ``GlobalTime`` (earliest time of the hits contributing to the pixel). The options :attr:`group_by_attribute` (copies of a splitting) and :attr:`attribute_policies` work as for the :class:`~.opengate.actors.digitizers.DigitizerAdderActor` (``max``, ``min``, ``first``, ``last``, ``energy_winner``; here ``energy_winner`` is the hit with the largest contribution to the signal of the pixel). All other attributes are copied from the hit with the largest contribution to the pixel.

.. code-block:: python

   hc = sim.add_actor("DigitizerHitsCollectionActor", "Hits")
   hc.attached_to = crystal
   hc.attributes = ["PostPosition", "TotalEnergyDeposit", "PreStepUniqueVolumeID",
                    "GlobalTime", "EventID"]

   pix = sim.add_actor("DigitizerChargeInductionActor", "Pixels")
   pix.attached_to = crystal
   pix.input_digi_collection = hc.name
   pix.pixel_size = [2.46 * mm, 2.46 * mm]
   pix.number_of_pixels = [128, 16]
   pix.cathode_side = "+z"
   pix.neighbours = 1
   pix.electron_mean_path = 60 * mm
   pix.hole_mean_path = 1.17 * mm
   pix.charge_cloud_sigma = 0.116 * mm
   pix.gain = 1.084
   pix.signal_threshold = 1 * keV
   # then DigitizerBlurringActor, DigitizerEnergyWindowsActor, DigitizerProjectionActor

Examples are available in test 150.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerChargeInductionActor


DigitizerBlurringActor
----------------------

Description
~~~~~~~~~~~

This module applies blurring to an attribute, such as time or energy. The method can be Gaussian, InverseSquare, or Linear:

For Gaussian blurring, specify the sigma or FWHM with `blur_sigma` or `blur_fwhm`.

For InverseSquare blurring, specify the reference energy value with `blur_reference_value` and the FWHM (at the reference energy) with `blur_resolution` (equation TBD).

For Linear blurring, specify `blur_reference_value`, `blur_slope`, and `blur_reference_value` (equation TBD).

.. code-block:: python

   bc = sim.add_actor("DigitizerBlurringActor", "Singles_with_blur")
   bc.output_filename = "output.root"
   bc.input_digi_collection = "Singles_readout"
   bc.blur_attribute = "GlobalTime"
   bc.blur_method = "Gaussian"
   bc.blur_fwhm = 100 * ns

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerBlurringActor


DigitizerSpatialBlurringActor
-----------------------------

Description
~~~~~~~~~~~

The :class:`~.opengate.actors.digitizers.DigitizerSpatialBlurringActor` blurs a position attribute (usually ``PostPosition``) with a Gaussian, independently along the three axes, to model the spatial resolution of the detector. The resolution is given as a standard deviation (``blur_sigma``) or a FWHM (``blur_fwhm``), one value or one per axis.

.. code-block:: python

   bc = sim.add_actor("DigitizerSpatialBlurringActor", "Singles_blur")
   bc.attached_to = crystal
   bc.input_digi_collection = sc.name
   bc.blur_attribute = "PostPosition"
   bc.blur_fwhm = [5 * mm, 5 * mm, 5 * mm]
   bc.edge_policy = "truncated"  # default
   bc.output_filename = "singles.root"

**Limits volume.** The blurring is done in the coordinate system of the *limits volume*, and its bounding box defines the limits used by ``edge_policy``. By default, it is the volume the actor is attached to: for a crystal block made of pixels, the limits are those of the block, so the blurred position can move from one pixel to another. Set ``limits_volume`` to a volume inside it (e.g. the pixel) to keep the blurred position in the volume where the digi is. When the volume is repeated (several heads, several blocks), the copy that contains the digi is used.

**Edge policy.** Near the limits, part of the Gaussian falls outside the volume. The ``edge_policy`` option defines what happens:

- ``"none"``: plain Gaussian, the blurred position may be outside the volume.
- ``"clamp"``: the positions outside are moved onto the boundary. This creates a peak of events exactly on the edges.
- ``"truncated"`` (default): truncated Gaussian. The Gaussian keeps the requested sigma, and the positions are drawn again until they are inside the limits. Near an edge, the blurred positions are therefore closer to the true position (the rms distance is *smaller* than sigma), and their mean is pushed inward. The model is: "same resolution everywhere, and no position outside the detector".
- ``"truncated_std"``: truncated Gaussian whose width is increased near the edges, so that the rms distance between the blurred and the true positions stays equal to sigma (when this is possible: the positions cannot be further than the volume allows). The model is: "the position error is the nominal resolution everywhere"; it corresponds to a resolution that degrades near the edges.

Far from the edges (more than ~2 sigma), all the policies give the same result. The figure shows the distribution of the blurred position, for a true position (orange) at 3, 1 and 0.3 sigma from an edge, with the rms distance to the true position. The choice matters little when sigma is small compared to the crystal (e.g. a SPECT camera: only a few mm at the border), but a lot for small pixels, where all the positions are close to an edge.

.. image:: ../figures/spatial_blurring_edge_policies.png
   :width: 700

The former options ``keep_in_solid_limits`` and ``use_truncated_Gaussian`` are still accepted: ``keep_in_solid_limits=True`` (with ``use_truncated_Gaussian=False``) is ``"clamp"``, both ``False`` is ``"none"``, and ``use_truncated_Gaussian=True`` is ``"truncated_std"``. They cannot be used together with ``edge_policy``.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerSpatialBlurringActor


DigitizerEnergyWindowsActor
---------------------------

Description
~~~~~~~~~~~

The :class:`~.opengate.actors.digitizers.DigitizerEnergyWindowsActor` is used in both PET and SPECT simulations to define energy windows that filter particles by energy range. This helps to reduce noise and select relevant events.

For PET, the window is centered around the 511 keV annihilation photon:

.. code-block:: python

   # EnergyWindows for PET
   ew = sim.add_actor("DigitizerEnergyWindowsActor", "EnergyWindows")
   ew.attached_to = hc.attached_to
   ew.input_digi_collection = "Singles"
   ew.channels = [{"name": ew.name, "min": 425 * keV, "max": 650 * keV}]  # 511 keV window
   ew.output_filename = root_name

For SPECT, the windows can be more complex, with multiple channels:

.. code-block:: python

   # EnergyWindows for SPECT
   ew = sim.add_actor("DigitizerEnergyWindowsActor", "EnergyWindows")
   ew.attached_to = hc.attached_to
   ew.input_digi_collection = "Singles"
   ew.channels = [
       {"name": "scatter", "min": 114 * keV, "max": 126 * keV},
       {"name": "peak140", "min": 126 * keV, "max": 154.55 * keV},  # Tc-99m
   ]
   ew.output_filename = hc.output_filename

For PET, refer to test037; for SPECT, refer to test028.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerEnergyWindowsActor


DigitizerProjectionActor
------------------------

Description
~~~~~~~~~~~

The :class:`~.opengate.actors.digitizers.DigitizerProjectionActor` generates 2D projections from digitized particle hits in SPECT or PET simulations. It takes input collections and creates a projection image based on predefined grid spacing and size.

.. code-block:: python

   proj = sim.add_actor("DigitizerProjectionActor", "Projection")
   proj.attached_to = hc.attached_to  # Attach to crystal volume
   proj.input_digi_collections = ["scatter", "peak140", "Singles"]  # Use multiple energy channels
   proj.spacing = [4.41806 * mm, 4.41806 * mm]  # Set pixel spacing in mm
   proj.size = [128, 128]  # Image size in pixels (128x128)
   proj.origin_as_image_center = False  # Origin is not at image center
   proj.output_filename = 'projection.mhd'

By default, the projection plane is the XY plane of the attached volume (the
positions are projected along its Z axis, i.e. the thickness of the detector is
expected along Z). For another plane, set ``detector_orientation_matrix``: it is the
rotation of the projection image with respect to the attached volume. With a
rotation R, the image axes are R·x and R·y, and the projection is along R·z. For
example, for a detector whose thickness is along X:

.. code-block:: python

   from scipy.spatial.transform import Rotation

   # image axes: -Z and Y of the volume, projection along X
   proj.detector_orientation_matrix = Rotation.from_euler(
       "y", 90, degrees=True
   ).as_matrix()

The written image does not store this rotation (its direction is the identity).
See test148, and the SPECT models in ``opengate.contrib.spect`` for other examples.

Refer to test028 for SPECT examples.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerProjectionActor


DigitizerEfficiencyActor
-------------------------

Description
~~~~~~~~~~~

This module simulates detection with non-100% efficiency, which can be set as a float between 0 and 1 (where 1 means all digis are stored). For each digi, a random number determines if the digi is kept.

.. code-block:: python

   ea = sim.add_actor("DigitizerEfficiencyActor", "Efficiency")
   ea.input_digi_collection = "Hits"
   ea.efficiency = 0.3

Refer to `test057 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test057_digit_efficiency.py>`_ for more details.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerEfficiencyActor


DigitizerDeadTimeActor
----------------------

Description
~~~~~~~~~~~

Dead time is the period following the detection of a single during which a detector cannot register a new event.
The :class:`~.opengate.actors.digitizers.DigitizerDeadTimeActor` simulates this effect by dropping singles that arrive within the dead time interval
after a previously accepted single, on a per-volume basis (set by `group_volume`, a name or a list of names, as for the adder).

Two policies are available, controlled by the `policy` parameter:

* **NonParalyzable** (default): the dead time interval is fixed in duration, starting from each accepted single.
Singles arriving during that interval are discarded, but do not extend it. This models, for example,
a detector that keeps accepting events after the dead time has elapsed regardless of what happened during the interval.
* **Paralyzable**: every single that arrives during the current dead time interval extends it by `dead_time` from the time of that single.
If the rate is very high, the detector can become fully paralyzed because each new single keeps resetting the interval.

The actor internally time-sorts its input digis using a buffer window controlled by `sorting_time` before applying the dead time logic.
This is necessary to correctly handle events from different threads or runs that may arrive out of order.

.. code-block:: python

    ns = gate.g4_units.ns

    dt = sim.add_actor("DigitizerDeadTimeActor", "Singles_after_deadtime")
    dt.attached_to = crystal.name
    dt.authorize_repeated_volumes = True
    dt.input_digi_collection = "Singles"
    dt.group_volume = crystal.name
    dt.dead_time = 1.0 * ns
    dt.policy = "NonParalyzable"  # or "Paralyzable"
    dt.output_filename = "singles.root"

Refer to `test100 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test100_deadtime_actor.py>`_ for an example.
The multi-threaded variant is in `test100_deadtime_actor_mt <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test100_deadtime_actor_mt.py>`_.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerDeadTimeActor


DigitizerPileupActor
--------------------

Description
~~~~~~~~~~~

Pile‑up occurs when multiple detector interactions happen within a time interval shorter than the resolving/shaping time. As a result,
their pulses overlap and cannot be distinguished as separate events.
The :class:`~.opengate.actors.digitizers.DigitizerPileupActor` simulates this by combining singles in the same volume
(set by `group_volume`, a name or a list of names, as for the adder) if they occur in a time interval set by `time_window`.

The actor applies the following rules to combine singles:

* The first single occurring after a time period of at least `time_window` without singles opens a time window of duration `time_window`.
* Any additional single occurring in that time window is merged with the other singles in that window.
* Depending on the value of `time_window_policy`, the time window may be extended if new singles arrive before the end of the current time window:
  * NonParalyzable (default): the time window remains fixed in duration, starting from the first single.
  * Paralyzable: the time window is extended to end `time_window` after the most recent single.
  * EnergyWinnerParalyzable: if the most recent single's deposited energy is higher than that of all preceding singles in the same time window,
  the time window is extended to end `time_window` after the most recent single.
* The resulting combined single gets an attribute value TotalEnergyDeposit that is the sum of the deposited energy of all singles in the window.
* The resulting combined single gets an attribute value PostPosition that depends on the value of `position_attribute_policy`:
  * EnergyWeightedCentroid (default): energy-weighted centroid of all singles in the window
  * EnergyWinner: position of the single with the highest deposited energy in the window
* All other attribute values of the resulting combined single are determined by the value of `attribute_policy`:
   * First (default): attribute values are taken from the first single in the window.
   * EnergyWinner: attribute values are taken from the single with the highest deposited energy in the window.
   * Last: attribute values are taken from the last single in the window.

To obtain the same pile-up behavior as in GATE 9, set the following options:

.. code-block:: python

   time_window_policy = "EnergyWinnerParalyzable"
   position_attribute_policy = "EnergyWinner"
   attribute_policy = "EnergyWinner"

.. code-block:: python

    pu = sim.add_actor("DigitizerPileupActor", "Singles_with_pileup")
    pu.input_digi_collection = "Singles"
    pu.group_volume = crystal.name
    pu.authorize_repeated_volumes = True
    pu.time_window = 100.0 * ns
    pu.output_filename = "singles.root"

Refer to test097 for an example.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerPileupActor


DigitizerOpticalGenerativeActor
-------------------------------

Description
~~~~~~~~~~~

The :class:`~.opengate.actors.digitizers.DigitizerOpticalGenerativeActor` replaces the tracking of optical photons with a generative model.
For every hit, it samples the number of scintillation photons as G4Scintillation does, with SCINTILLATIONYIELD and RESOLUTIONSCALE of the crystal material taken from ``optical_properties_file``.
The model then generates these photons from the hit position in the module-local frame, and the actor stores one digi per photon.
The model can run on the CPU, but a GPU is recommended.

The input collection needs TotalEnergyDeposit, PostPositionLocalModule and GlobalTime.
The module is the mother volume of the crystal, so the crystals have to be placed directly inside the module volume.
A bundle expects the module to be built with x along the depth, y transverse and z axial.

The generator is usually a model bundle, a directory or zip file with the model and a manifest, see `generative_bundle_contract.md <https://github.com/OpenGATE/opengate/blob/master/docs/generative_bundle_contract.md>`_.
The manifest declares the output attributes, the axes and how the model is called.
In ``scalar`` mode the model is called once per hit.
In ``vector`` mode the photons of several hits are pooled into calls of a fixed size, also across events.
If another digitizer reads the output, set ``event_wise_pooled = True`` so that the pool is emptied at the end of every event.
A bundle can also carry an efficiency map, which reduces the number of photons per hit before the model is called. ``efficiency_scale`` multiplies the map.

Instead of a bundle, any object with ``generate_batch(x, y, z, time, n_photons)`` can be used.
It is called once per hit, and ``outputs`` has to declare its columns.

Besides the declared attributes, each photon gets SourceHitIndex, the index of the hit it comes from.

.. code-block:: python

   hc = sim.add_actor("DigitizerHitsCollectionActor", "Hits")
   hc.attached_to = crystal.name
   hc.authorize_repeated_volumes = True
   hc.attributes = ["TotalEnergyDeposit", "PostPositionLocalModule", "GlobalTime"]

   og = sim.add_actor("DigitizerOpticalGenerativeActor", "SyntheticPhotons")
   og.attached_to = crystal.name
   og.authorize_repeated_volumes = True
   og.input_digi_collection = hc.name
   og.generator = "path/to/bundle"
   og.output_filename = "photons.root"

Refer to `test160 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test160_optical_generative_actor.py>`_ for a plain generator object,
to `test162 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test162_generative_bundle_actor_integration.py>`_ for a bundle
and to `test163 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test163_pooled_step2_pooled.py>`_ for the pooled mode.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.DigitizerOpticalGenerativeActor



Coincidence Sorter
------------------

Coincidence sorting finds pairs of coincident singles within a defined time window and groups them into coincidence events. Various policies are available for handling multiple coincidences.

It can be performed on-line during the simulation with the :class:`~.opengate.actors.digitizers.CoincidenceSorterActor`, or off-line after the simulation with the `CoincidenceSorter` class.

.. code-block:: python

   # On-line coincidence sorting (minimal example)
   cc = sim.add_actor("CoincidenceSorterActor", "Coincidences")
   cc.input_digi_collection = "Singles"
   cc.window = 1e-9 * sec
   cc.output_filename = "coincidences.root"

.. code-block:: python

   # Off-line coincidence sorting (minimal example)
   from opengate.actors.coincidences import CoincidenceSorter
   sorter = CoincidenceSorter()
   sorter.window = 1e-9 * sec
   coincidences_pd = sorter.run("singles.root", "Singles")

Coincidences with oblique lines of response can be excluded by limiting the axial distance between their two singles (`max_axial_distance`).
Likewise, coincidences between adjacent detectors can be excluded by imposing a minimum transaxial distance (`min_transaxial_distance`).
The `transaxial_plane` can be `"XY"`, `"YZ"`, or `"XZ"`, depending on the scanner geometry.
Coincidences that comply with the given `max_distance_axial` and `max_distance_axial` are referred to
as "good pairs" in the definitions below.

The following policies are supported to deal with multiple coincidences in the same time window:

- **RemoveMultiples**: No multiple coincidences are accepted, even if there are good pairs.
- **TakeAllGoods**: Each good pair is considered.
- **TakeWinnerOfGoods**: From all good pairs, only the one with the highest energy is considered.
- **TakeIfOnlyOneGood**: If exactly one good pair exists, keep it, otherwise discard all pairs.
- **TakeWinnerIfIsGood**: If the highest energy pair is good, take it, otherwise discard all pairs.
- **TakeWinnerIfAllAreGoods**: If all pairs are good, then take the one with the highest energy, otherwise discard all pairs.

On-line coincidence sorting does not require saving singles to a file,
which is more economical in terms of disk space if the singles are not needed after the simulation.

With off-line coincidence sorting, coincidences are returned from the `CoincidenceSorter.run()`` method as a pandas DataFrame.
Alternatively, `output_file_path` can be specified for saving the coincidences to a file. In this case, the run() method returns `None`.
The output file format is ROOT, except when the extension of `output_file_path` indicates that HDF5 format should be used (`.hdf5` or `h5`).
Saving coincidences to a file is recommended when processing large numbers of singles, to avoid running out of memory.
A current limitation of off-line coincidence sorting is that a delayed time window is not supported.

Refer to `test072 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors>`_ and `test098 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors>`_
for examples of off-line and on-line coincidence sorting, respectively.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.digitizers.CoincidenceSorterActor

CCMod offline tools
------------------------------------
A few functionalities from the Compton camera module (CCMod) have been added.
These tools are currently available only for offline use.

Ideal singles
~~~~~~~~~~~~~

The ``ccmod_ideal_singles`` function uses as input a PhaseSpace file that stores all steps  n the slected volume (Compton camera volume), including those with zero energy deposition.  The following attributes are needed : "EventID", "PostPosition_X", "PostPosition_Y", "PostPosition_Z", "ProcessDefinedStep", "PreKineticEnergy", "PostKineticEnergy", "PDGCode", "ParentID". It  filters hits with "PDGCode" = 22 and "ParentID" equals to 0 and "ProcessDefinedStep" different from "Transportation" and "Rayl". Therefore, for a gamma source, it stores only the photonic interactions (except Rayleigh) of the primary photons. In order to use this function for ion sources the "ParentID"  corresponding to the primary photons should be selected. This function also creates a new attribute "IdealTotalEnergyDeposit" using the "PreKineticEnergy" and "PostKineticEnergy"  of the photons at each interaction. Therefore, we can recover Compton and Photoelectric interactions with the correct  position and the  ideal energy deposition obtained from the energy lost by the photon in the interaction.  Position  information and "EventID" are needed for the following steps when coincidences or cones are created.

.. code-block:: python

	root_file = uproot.open(root_filename)
	phSp_tree = root_file["PhaseSpace"]
	data = phSp_tree.arrays(library="pd")
	data_singles = ccmod_ideal_singles(data)


See `test096 step1 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors>`_ for an example simulation that generates the PhaseSpace file.

Ideal coincidences
~~~~~~~~~~~~~~~~~~
The ``ccmod_ideal_coincidences`` sorts entries (hits or singles)  by eventID and groups them into coincidence events by adding a coincidence identification attribute  "CoincID". This function can be used with hits or singles (ideal or not). It adds the "CoincID" attribute to the data when more than two entries have the same eventID, and removes entries where the eventID value appears only once. The input and output are a pandas data frame.

.. code-block:: python

	data_coinc = ccmod_ideal_coincidences(data_singles)

Create cones
~~~~~~~~~~~~
The ``ccmod_make_cones``  takes the pandas data frame for coincidences (i.e. with "CoincID" attribute). Attributes for position and energy must be present.
The name of these attributes can be specified in the function. By default  "TotalEnergyDeposit", "PostPosition_X", "PostPosition_Y" and  "PostPosition_Z" are employed. This function creates a new data frame with the information needed to create Compton cones. The new attributes for each "CoincID" value (each entry) are   "Energy1" (energy of the first interaction of the coincidence), "EnergyRest" (the energy corresponding to the rest of the interactions in the coincidence), and the position of the first ("X1", "Y1", "Z1") and second  interaction ("X2", "Y2", "Z2").

In the following example cones are created using the "IdealTotalEnergyDeposit" attribute instead of "TotalEnergyDeposit".


.. code-block:: python

    data_cones = ccmod_make_cones(data_coinc,energy_key_name = "IdealTotalEnergyDeposit", posX_key_name = "PostPosition_X", posY_key_name = "PostPosition_Y",posZ_key_name = "PostPosition_Z")





Refer to `test096 step2 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors>`_ for more details.

ARFActor and ARFTrainingDatasetActor
------------------------------------

Description
~~~~~~~~~~~

The Angular Response Function (ARF) is a method designed to accelerate SPECT simulations by replacing full particle tracking within the SPECT head (collimator and crystal) with an analytical function. This function provides the detection probability of a photon across all energy windows based on its direction and energy. Specifically, ARF estimates the probability that an incident photon will interact with or pass through the collimator and reach the detector plane at a specified energy window. By approximating the SPECT head’s behavior in this manner, ARF allows for faster planar and SPECT simulations. Using ARF involves three steps:

1.	Create a training dataset.
2.	Build the ARF function.
3.	Apply the trained ARF to enhance simulation efficiency.

.. warning::
  Ensure that torch and garf (Gate ARF) packages are installed prior to use. Install them with: ``pip install torch gaga_phsp garf``

Step 1: Creating the Training Dataset
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The initial step involves creating a dataset for training. This can be implemented by following the example in `test043_garf_training_dataset.py <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/test043_garf_training_dataset.py>`_ . Configure a simplified simulation to emit photons across the expected energy range (e.g., slightly above 140.5 keV for Tc99m) through the SPECT head, recording detected counts. The `ARFTrainingDatasetActor` is utilized here, with input from a detector plane positioned directly in front of the collimator. This actor stores detected counts per energy window in a ROOT file. For efficiency, a Russian roulette technique reduces the data size for photons with low detection probabilities due to large incident angles. Users must specify energy windows by referencing the name of the `DigitizerEnergyWindowsActor` associated with the SPECT system.

.. code-block:: python

    # arf actor for building the training dataset
    arf = sim.add_actor("ARFTrainingDatasetActor", "my_arf_actor")
    arf.attached_to = detector_plane.name
    arf.output_filename = "arf_training_dataset.root"
    arf.energy_windows_actor = ene_win_actor.name
    arf.russian_roulette = 50


Step 2: Training the ARF Model
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

After generating the dataset, train the ARF model using garf_train, which trains a neural network to represent the ARF function. This requires the previous dataset as input, with training options specified in a JSON configuration file (e.g., `train_arf_v058.json` in `tests/data/test043`). A suitable GPU is recommended for training. The output is a .pth file containing the trained model and its associated weights.

.. code-block:: bash

    garf_train  train_arf_v058.json arf_training_dataset.root arf.pth

Step 3: Using the Trained ARF Model in Simulation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~


With the trained model (.pth file), you can now substitute direct photon tracking in the SPECT head with the ARF model. This is accomplished with the `ARFActor`, which takes the trained .pth file, consider a detector plane, and generates a 2D projection image with estimated detection counts. Note that the values represent probabilities rather than integer counts, as this is a variance reduction method. Although the computation time per particle is comparable to full tracking, ARF accelerates convergence towards the mean counts across all pixels. Consequently, an ARF-based simulation can achieve the same noise level as a traditional simulation but with up to 5-10 times fewer particles. The `distance_to_crystal` parameter defines the spacing between the detector plane and the crystal center, allowing for positional correction in the 2D projection.

.. code-block:: python

    arf = sim.add_actor("ARFActor", "arf")
    arf.attached_to = detector_plane
    arf.output_filename = "projection.mhd"
    arf.image_size = [128, 128]
    arf.image_spacing = [4.41806 * mm, 4.41806 * mm]
    arf.verbose_batch = True
    arf.distance_to_crystal = 74.625 * mm
    arf.pth_filename = "arf.pth"
    arf.batch_size = 2e5
    arf.gpu_mode = "auto"


Reference
~~~~~~~~~

The source code for garf is here : https://github.com/OpenGATE/garf
The associated publication is:

    Learning SPECT detector angular response function with neural network for accelerating Monte-Carlo simulations. Sarrut D, Krah N, Badel JN, Létang JM. Phys Med Biol. 2018 Oct 17;63(20):205013. doi: 10.1088/1361-6560/aae331.  https://www.ncbi.nlm.nih.gov/pubmed/30238925

.. autoclass:: opengate.actors.arfactors.ARFTrainingDatasetActor
.. autoclass:: opengate.actors.arfactors.ARFActor

LETActor
--------

.. note::
   Documentation TODO. Refer to test050 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test050_let_actor_letd_mt.py>`_ for current examples.


BremsstrahlungSplittingActor
----------------------------

Description
~~~~~~~~~~~

This actor replicates the behaviour of the bremsstrahlung splitting which can be used using GEANT4 command line.
When an electron or a positron occurs a bremsstrahlung process, the interaction is split in splitting_factor particles, with
a weight of 1/splitting_factor.

.. code-block:: python

    nb_split = 100
    brem_splitting_actor = sim.add_actor("BremSplittingActor", "eBremSplittingW")
    brem_splitting_actor.attached_to = W_tubs.name
    brem_splitting_actor.splitting_factor = nb_split
    brem_splitting_actor.particles = "e-", "e+"

To be noted that the GEANT4 command line is a more straightforward way to obtain the same result.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.biasingactors.BremsstrahlungSplittingActor

VolumeEntrySplittingActor
-------------------------

Description
~~~~~~~~~~~

Geometrical splitting at the entry of some volumes. When a particle enters one of the ``split_volumes`` (or one of their daughters) from outside of them, it is split into ``splitting_factor`` copies: the particle itself, with its weight divided by the splitting factor, and the other copies, added as secondaries at the same point, with the same direction, energy, polarization, time and weight. Only the selected ``particles`` (default: gamma) within the energy range (``min_energy``, ``max_energy``) are split. A particle that leaves the split volumes and enters them again is split again.

The actor is attached to a volume that contains the split volumes (their mother, or the world): the split happens at the end of the step that reaches the split volume, so that all the steps inside have the new weight. It is a plain actor, not a Geant4 biasing operator: the physics list is not changed.

Typical use: the crystal of a detector with a low efficiency. Many particles reach the detector without being detected; splitting those that reach the crystal reduces the variance due to the interactions in the crystal, at the cost of tracking the copies there.

The copies of one particle in one crystal must not be added together by the digitizer (the adder sums the hits of an event per volume and per weight, and the copies have the same weight). Each copy must be identified with a :class:`~.opengate.auxiliary_attributes.SplitCopyIDAttribute`, stored in the hits, and used by the adder, readout or charge induction actor with the option ``group_by_attribute``:

.. code-block:: python

    copy_id = sim.activate_auxiliary_attribute("SplitCopyIDAttribute", "copy_id")

    split = sim.add_actor("VolumeEntrySplittingActor", "split")
    split.attached_to = "head"
    split.split_volumes = ["crystal"]
    split.splitting_factor = 10
    split.copy_id_attribute = copy_id.name

    hc = sim.add_actor("DigitizerHitsCollectionActor", "hits")
    hc.attached_to = "crystal"
    hc.attributes = ["TotalEnergyDeposit", "PostPosition", "PreStepUniqueVolumeID",
                     "GlobalTime", "Weight", copy_id.name]

    sc = sim.add_actor("DigitizerAdderActor", "singles")
    sc.input_digi_collection = hc.name
    sc.group_by_attribute = copy_id.name

The singles then have the weight 1 / splitting_factor: the counts are the sum of the weights. Without the grouping, the copies are added together into wrong singles (e.g. with twice the energy of the photon). See `test167 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test167_volume_entry_splitting.py>`_.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.biasingactors.VolumeEntrySplittingActor

VolumeExitCloningActor
----------------------

Description
~~~~~~~~~~~

Clones of the particles that exit a volume, moved by rigid transforms. The actor is attached to a volume (e.g. a patient). When a selected particle (``particles``, default gamma, within ``min_energy`` and ``max_energy``) leaves this volume, one clone per transform is created as a secondary: clone k is the particle moved by the rotation ``rotations[k]`` then the translation ``translations[k]`` (position, direction and polarization), with the weight of the particle times ``weights[k]``. The particle itself is then killed, unless ``keep_original`` is True.

Each clone usually reaches its own copy of the detector, placed by the user with the same transform: the particles that leave the patient are then used for several detector positions (e.g. the positions of a SPECT acquisition), or several detector designs, in one event. Each copy of the detector gives its own counts; the counts of the copies are correlated (the same particles), so a difference between two designs is much less noisy than with two separate simulations. The copies must be far enough apart that a clone does not reach another copy: a world of vacuum (``G4_Galactic``) helps, as the clones then fly in straight lines between the copies. If a copy of the patient is placed with each detector (for the particles that come back from the detector), it must be another volume than the attached one.

A world of vacuum has a pitfall: a particle that leaves the region of one copy (e.g. scattered in its detector) flies to another copy and is counted there, which biases the counts (about +1 % in a SPECT test). Kill the particles that leave the region of each copy, e.g. with thin slabs around it and a ``KillActor``.

With ``acceptance_boxes`` (one list of boxes per clone), clone k is only created if its straight line, from its position along its direction, meets one of its boxes (in the frame of the clone, i.e. after the transform). A box is a dict with ``center``, ``size`` (full lengths) and optionally ``rotation`` (3x3, box to world). The clones that cannot reach a detector are then not tracked, which can halve the time when the detectors cover a small solid angle. A clone that would reach a detector only after a scatter outside its boxes is lost: take the boxes a bit larger than the detectors (with 1 cm around the collimators of a SPECT head, the counts were 0.6-1 % lower). The number of clones not created is in ``clone.number_of_rejected_clones``.

With ``clone_at="step_start"`` (default ``"exit"``), the clones start at the start of the step that leaves the volume, i.e. the last interaction or volume change inside it, instead of the exit point; each clone flies this last segment again in its own region. Use it when the regions hold something inside the hull of the attached volume, e.g. when the actor is attached to a convex envelope of the patient and a part of the detector (a cover) comes closer to the patient than the envelope: the clones then cross this part as the particle would have, and the copies of the patient need no copy of the envelope. The particle and its clones both sample the attenuation of this last segment, so the attached volume should be of low density there (air or vacuum).

With ``subsets`` (a list of lists of clone indices), the particles of event i are only cloned to the clones of subset i mod (number of subsets). With ``copy_id_attribute`` (the name of an active :class:`~.opengate.auxiliary_attributes.SplitCopyIDAttribute`), each clone gets its own copy ID and a particle with a non-zero copy ID is never cloned: a clone that comes back into the attached volume is not cloned again.

.. code-block:: python

    copy_id = sim.activate_auxiliary_attribute("SplitCopyIDAttribute", "copy_id")

    clone = sim.add_actor("VolumeExitCloningActor", "clone")
    clone.attached_to = "patient"
    clone.translations = [[0, 0, 3 * m], [0, 0, -3 * m]]
    clone.rotations = [Rotation.identity().as_matrix(),
                       Rotation.from_euler("z", 90, degrees=True).as_matrix()]
    clone.weights = [1, 1]
    clone.copy_id_attribute = copy_id.name

The numbers of cloned particles and of clones are in ``clone.number_of_cloned_particles`` and ``clone.number_of_clones`` after the run. See `test168 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/actors/test168_volume_exit_cloning.py>`_.

Reference
~~~~~~~~~

.. autoclass:: opengate.actors.biasingactors.VolumeExitCloningActor

Free Flight Actors and Directional Biasing
------------------------------------------

Description
~~~~~~~~~~~

Free Flight is a variance reduction technique (VRT) designed to accelerate simulations, particularly in SPECT imaging, by replacing stochastic particle transport with analytical probability calculations. Instead of tracking a photon step-by-step through a collimator or SPECT head, these actors analytically "project" the probability of a photon reaching a target volume (like a detector plane) without interaction. See `[Sarrut et al, PMB, 2026] <https://doi.org/10.1088/1361-6560/ae622a>`_.

OpenGATE provides two main actors for this purpose:

* **GammaFreeFlightActor**: Primarily used for "primary" photons (unscattered) or those originating directly from the source.
* **ScatterSplittingFreeFlightActor**: Used to handle photons that undergo Compton or Rayleigh scattering within a volume, such as a patient phantom.

GammaFreeFlightActor
~~~~~~~~~~~~~~~~~~~~

This actor is typically attached to the world or a specific phantom volume. It ensures that photons directed towards the detector are accounted for analytically[cite: 249]. It is often used in conjunction with **Forced Direction** or **Angular Acceptance** source settings to focus the simulation on the detector's field of view.

.. code-block:: python

   # Add the actor to the simulation
   ff = sim.add_actor("GammaFreeFlightActor", "ff")
   ff.attached_to = "world"

   # Optionally exclude specific volumes like the detector crystal
   # to let standard Geant4 tracking take over once the particle reaches the detector.
   ff.exclude_volumes = ["spect_1_crystal"]


Angular Acceptance and Forced Direction Policies
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When configuring directional biasing, the choice of policy is important.

.. warning::
   The **Rejection** policy should only be used when the acceptance probability is spatially uniform (e.g., for point sources or far-field approximations). When the acceptance probability varies spatially, as is common with volumetric sources near a detector, this policy introduces a systematic spatial bias by "warping" the simulated activity distribution.

For quantitative SPECT simulations, use one of the following:

* **ForceDirection (Recommended)**: This forces particles into the acceptance cone and adjusts their statistical weight (w = w_initial * P_acc). This preserves the correct spatial activity distribution.
* **ZeroEnergy (or Kill)**: This maintains correct timing and event counts by simply terminating particles that fall outside the acceptance criteria, though it is less computationally efficient than weighting.

**Multi-Target Strategy**: For systems with multiple detector heads, use the "Copy Source" method. Create N copies of the source, each targeting a different detector. If the angular acceptance cones of the targets **do not overlap**, maintain the full activity A for each copy to ensure correct absolute counts in each detector head. If the cones **do overlap**, another strategy is needed to avoid double counting, such as splitting the activity A across the N copies (A/N) or using a single source with an acceptance cone that encompasses all targets. This is not currently implemented in OpenGATE but is planned for future releases.



ScatterSplittingFreeFlightActor
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``ScatterSplittingFreeFlightActor`` handles the calculation of scattered radiation contributions. When a photon interacts, this actor "splits" the interaction into multiple analytical paths directed toward the detector, weighted by the physics of the interaction (e.g., Klein-Nishina cross-section).

* **compton_splitting_factor / rayleigh_splitting_factor**: Defines how many analytical photons are generated per interaction.
* **kill_interacting_in_volumes**: Volumes where the original interacting particle should be stopped to avoid double counting.
* **angular_acceptance**: Filters the analytical scattered photons to only those heading toward the detector.

.. code-block:: python

   ff_sc = sim.add_actor("ScatterSplittingFreeFlightActor", "ff_scatter")
   ff_sc.attached_to = "world"
   ff_sc.exclude_volumes = ["spect_1_crystal"]
   ff_sc.kill_interacting_in_volumes = ["spect_1_crystal"]

   # Splitting configuration
   ff_sc.compton_splitting_factor = 50
   ff_sc.rayleigh_splitting_factor = 50

   # Direct scattered photons only towards the SPECT head
   ff_sc.angular_acceptance.policy = "Rejection"
   ff_sc.angular_acceptance.target_volumes = ["spect_1"]
   ff_sc.angular_acceptance.angle_tolerance_max = 10 * gate.g4_units.deg



Merging and Uncertainty Calculation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Because Free Flight separates simulations into primary and scatter components, results must be merged offline. To obtain a statistically sound result, one must sum the mean counts per event from each step and propagate the variance.

The helper function ``merge_freeflight_uncertainty`` automates this by processing the ``counts.mhd`` and ``squared_counts.mhd`` files from each subfolder (e.g., primary, scatter).

**Statistical Equations:**

* Let $C_i$ be the raw counts and $C2_i$ the squared counts for step $i$ with $N_i$ events.
* Mean per event: $E[X_i] = C_i / N_i$.
* Variance of the mean: $Var(E[X_i]) = (E[X_i^2] - (E[X_i])^2) / (N_i - 1)$.
* Total Mean: $E[X_{total}] = \sum E[X_i]$.
* Final Relative Uncertainty: $R = \frac{\sqrt{\sum Var(E[X_i])}}{E[X_{total}]}$.

**Usage of Helpers:**

.. code-block:: python

   from opengate.contrib.spect.spect_freeflight_helpers import merge_freeflight_uncertainty
   from pathlib import Path

   # Define parameters
   folder = Path("./output_simu")
   ref_n = 1e8  # Target reference number of events
   subfolders = ["primary", "scatter"]
   num_events = [1e6, 2e5]  # Number of simulated events in each subfolder

   # Merge images and calculate uncertainty for head 0
   merge_freeflight_uncertainty(
       folder,
       ref_n,
       subfolders,
       num_events,
       counts_filename="projection_0_counts.mhd",
       squared_counts_filename="projection_0_squared_counts.mhd",
       output_filename="relative_uncertainty_0.mhd"
   )



Reference
~~~~~~~~~

.. autoclass:: opengate.actors.biasingactors.GammaFreeFlightActor
.. autoclass:: opengate.actors.biasingactors.ScatterSplittingFreeFlightActor

.. autofunction:: opengate.contrib.spect.spect_freeflight_helpers.merge_freeflight_uncertainty


Voxelized Prompt-Gamma Actors
-----------------------------

Description
~~~~~~~~~~~

There are two actors to compute the 4D prompt-gamma (PG) energy and time distributions:

* **VoxelizedPromptGammaAnalogActor** for the analog Monte Carlo,
* **VoxelizedPromptGammaTLEActor** for the track-length estimator (vpgTLE).

Both variations have boolean variables to activate the computation of the energy and/or time distribution for proton and/or neutron particles.
For example for the analog:

.. code-block:: python

    vpg_analog = sim.add_actor("VoxelizedPromptGammaAnalogActor", "vpg_analog")
    vpg_analog.prot_E.active = True
    vpg_analog.neutr_E.active = True
    vpg_analog.prot_tof.active = True
    vpg_analog.neutr_tof.active = True

and for the vpgTLE:

.. code-block:: python

    vpg_tle = sim.add_actor("VoxelizedPromptGammaTLEActor", "vpg_tle")
    vpg_tle.prot_E.active = True
    vpg_tle.neutr_E.active = True
    vpg_tle.prot_tof.active = True
    vpg_tle.neutr_tof.active = True

In addition, the PG time distribution computed by the vpgTLE actor can be weigthed by a PG emission yield,
a 1D vector indexed by the proton or neutron energy. It makes it possible to take into account the fact that
when the proton kinetic energy is small (below a few tens of MeV), the prompt gamma yield can be small.
These vectors should represent an composition-averaged human material, and they are computed off-line and stored
in the PG database (ROOT file).

.. code-block:: python

   # Get the 1D PG yield computed for a human-averaged material, for proton and neutron inelastic processes
   with uproot.open(paths.data / "test081_pgtle" / "data_merge_proton.root") as root_file:
      vect_p = root_file["standard_Weight"]["Weight"].to_numpy()[0]
   with uproot.open(paths.data / "test081_pgtle" / "data_merge_neutron.root") as root_file:
      vect_n = root_file["standard_Weight"]["Weight"].to_numpy()[0]

   vpg_tle.weight = True
   vpg_tle.vect_p = vect_p
   vpg_tle.vect_n = vect_n


Reference
~~~~~~~~~

.. autoclass:: opengate.actors.pgactors.VoxelizedPromptGammaAnalogActor
.. autoclass:: opengate.actors.pgactors.VoxelizedPromptGammaTLEActor
.. autoproperty:: opengate.actors.digitizers.DigitizerBase.authorize_repeated_volumes
.. autoproperty:: opengate.actors.digitizers.DigitizerReadoutActor.discretize_volume
.. autoproperty:: opengate.sources.base.SourceBase.half_life
.. automethod:: opengate.managers.VolumeManager.dump_volume_tree
