Initialization sequence for actors
==================================


Here is the chronological initialization sequence for actors, mapping the bridge between Python and C++.

Single threaded (ST) Initialization Sequence
--------------------------------------------

1. ``actor_engine.initialize()`` (Python): Python master loop triggers actor configuration before Geant4 builds the geometry.
2. ``InitializeUserInfo()`` & ``InitializeCpp()`` (C++): Extracts parameters from the Python dictionary (e.g., splitting factors, kill volumes) and registers the C++ actor instance.
3. ``g4_RunManager.Initialize()`` (C++): Geant4 constructs the master mass and parallel geometries.
4. ``ConstructSDandField()`` (Python/C++): Geant4 triggers OpenGATE to handle sensitive detectors and biasing operators. The actors are collected for each logical volume first; then one sensitive detector (``GateMultiFunctionalDetector``, the actors are its primitives) is created per distinct list of actors and set on all the volumes that share it (``register_sensitive_detectors`` in ``engines.py``). Geant4 calls every sensitive detector at the start and end of each event, so one detector per volume would cost time in geometries with many volumes.
5. ``ConfigureForWorker()`` (C++): The actor looks up the main ``G4LogicalVolume`` and attaches itself (and to all daughter volumes).
6. ``actor_engine.register_actions()`` (Python): Binds the Python actor to the master thread's Tracking, Stepping, Event, and Run action lists.
7. ``StartTracking()`` (C++): Triggered natively by Geant4 when a particle track begins, resetting tracking flags.


Multithreaded (MT) Initialization Sequence
------------------------------------------

1. ``actor_engine.initialize()`` (Python): Executed strictly on the Master Thread to push Python parameters to C++ before workers exist.
2. ``InitializeUserInfo()`` & ``InitializeCpp()`` (C++): Executes on the Master Thread to save variables (must *not* initialize thread-local pointers here).
3. ``g4_RunManager.InitializeWithoutFakeRun()`` (C++): Geant4 builds the master geometry but holds off on worker creation.
4. ``FakeBeamOn()`` (C++): Geant4 officially spawns the worker threads.
5. ``ConstructSDandField()`` (Python/C++): Triggered by Geant4 independently *for every single worker thread*.
6. ``ConfigureForWorker()`` (C++): Called per worker. The actor securely attaches itself to the thread-local instances of the ``G4LogicalVolume``.
7. ``actor_engine.register_actions()`` (Python): Binds the Python actor to the newly created, thread-local Geant4 action lists.
8. ``PreUserTrackingAction()`` (C++): OpenGATE's mandatory MT hook to force tracking initialization (since Geant4 skips native ``StartTracking`` for MT biasing operators).
9. ``StartTracking()`` (C++): Triggered by ``PreUserTrackingAction``. Lazy-initializes the thread-local caches (``threadLocalData.Get()``), instantiates the thread-local operations, and resets flags.


Per-event actions of the digitizer actors
-----------------------------------------

Every actor with a ``BeginOfEventAction`` or an ``EndOfEventAction`` is called at each event by ``GateEventAction``. In a detector simulation, most events never reach the detector, but each digitizer actor is still called twice per event. These calls do nothing when there is no hit, but they cost time (thread-local lookups in the digi collections), up to a third of the event loop with tens of digitizer actors.

So each actor has a ``fEventActionsPolicy`` (``GateVActor.h``):

- ``kAlwaysCallEventActions`` (default of ``GateVActor``): always called.
- ``kSkipEventActionsWithoutHit`` (default of ``GateVDigitizerWithOutputActor``): the event actions only process the digi of the current event. ``EndOfEventAction`` is skipped when no digi was filled in the event, ``BeginOfEventAction`` when none was filled in the previous event. The digitizer modules (adder, readout, blurring, spatial blurring, efficiency, charge induction) get it from the base class. The hits collection, energy windows and projection actors derive from ``GateVActor`` and set it themselves.
- ``kKeepsDigiAcrossEvents``: the actor keeps digi across events and may output digi in an event without hit (pileup, dead time, coincidence sorter). If one such actor is present, no actor is skipped.

A per-thread flag (``GateVActor::HitInEventFlag()``) is set when a digi collection is filled from a step (``GateDigiCollection::FillHits``) or with an empty value, read and reset by ``GateEventAction`` at the start of each event, and set at the start of each run. A new digitizer module derived from ``GateVDigitizerWithOutputActor`` must set ``kKeepsDigiAcrossEvents`` if it keeps digi from one event to the next. Other new actors keep the default and need nothing.
