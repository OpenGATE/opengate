Coincidence Detection in Multi-Threaded Simulations
====================================================

This document describes the design of ``GateTimeSorter`` and
``GateCoincidenceSorterActor`` and how they cooperate to perform coincidence
detection in a multi-threaded GATE simulation.  It targets GATE developers
who want to understand, extend, or debug this subsystem.


Problem Statement
-----------------

In a multi-threaded simulation each worker thread runs an independent
event loop and produces its own per-thread digi stream.  Those streams are
**not globally time-sorted**: a single ``EndOfEventAction`` call on thread *A*
may produce digis with a lower ``GlobalTime`` than digis that were produced
moments earlier on thread *B*.

Coincidence detection requires a **single, globally time-ordered digi stream**
because a coincidence pair may consist of two singles originating from primary
events simulated in *different threads* (random coincidences).
Such a pair will never be found by an algorithm that only inspects one thread's
output at a time.

``GateTimeSorter`` solves this by merging all per-thread digi streams into one
time-sorted stream.  ``GateCoincidenceSorterActor`` consumes that stream to
identify coincidence pairs.


Component Overview
------------------

``GateTimeSorter`` (``GateTimeSorter.h/.cpp``)
    A self-contained merge-sorter.  It is not a GATE actor but a helper object
    owned by a digitizer actor.  ``GateDigitizerDeadTimeActor``,
    ``GateDigitizerPileupActor``, and ``GateCoincidenceSorterActor`` each have
    their own ``GateTimeSorter`` instance, and several of these actors can be
    chained one after another in the same digitizer pipeline.  It manages
    several internal digi collections (see `Data-Flow Diagram`_) and exposes
    operations that callers use via the higher-level wrappers
    ``OnEndOfEventAction()`` and ``OnEndOfRunAction()``:

    * ``Ingest()``  — copies the calling thread's digis into a shared
      ingestion buffer.  Always mutex-protected; deliberately minimal.
    * A thread-synchronization barrier (optional, see
      `Phase 2 — Thread Synchronization Barrier`_) that periodically forces
      threads to catch up with each other, bounding the memory growth caused
      by ``GlobalTime`` divergence between threads.  Active only in the
      *most upstream* ``GateTimeSorter`` instance of the pipeline.
    * ``Process()`` — sorts the buffered digis and drains the oldest ones to
      the output collection.  Only one thread executes this at a time,
      selected via a compare-and-swap race (see `Phase 3 — Sorting and Output`_).
    * ``Flush()``   — drains all remaining sorted digis at end-of-run,
      without applying the sorting window.

``GateCoincidenceSorterActor`` (``GateCoincidenceSorterActor.h/.cpp``)
    A standard GATE actor.  In ``EndOfEventAction`` it passes a lambda to
    ``OnEndOfEventAction()``.  The time sorter first calls ``Ingest()`` and,
    when conditions are met, calls ``Process()`` followed by the lambda.
    The lambda calls ``ProcessTimeSortedSingles()`` (copies new time-sorted
    digis into a local temporary storage) and ``DetectCoincidences()``
    (scans that storage for coincidence pairs and writes them to the output
    collection).


Data-Flow Diagram
-----------------

Solid arrows show the forward data path.  Dashed arrows (``- ->``) show
memory-reclamation paths.

.. code-block:: text

    +------------------ GateTimeSorter ----------------------------------+
    |                                                                    |
    |  Thread 0    Thread 1   ...   Thread N                             |
    |      |           |                |                                |
    |      +--------- Ingest() [mutex] -+                                |
    |                       |                                            |
    |                       v                                            |
    |               fIngestionBufferA  <-- all threads write here        |
    |                       |                                            |
    |          [buffer swap under mutex, inside Process()]               |
    |                       |                                            |
    |                       v                                            |
    |               fIngestionBufferB  <-- read only by Process()        |
    |                       |                                            |
    |              [sort into min-heap]                                  |
    |                       |                                            |
    |                       v                                            |
    |   fSortedCollectionA + fSortedIndicesA (min-heap)                  |
    |                       |                                            |
    |    [drain: most-recently-arrived time - oldest queued time         |
    |            > fSortingWindow]                                       |
    |                       |                                            |
    |                       v                                            |
    |               fOutputCollection                                    |
    |                                                                    |
    |   - - Memory reclamation (Prune): - -                              |
    |   surviving digis: fSortedCollectionA - -> fSortedCollectionB,    |
    |   fSortedCollectionA cleared, fSortedCollectionA <-> B swapped    |
    |                                                                    |
    +------------------------------+-------------------------------------+
                                   |
                   ProcessTimeSortedSingles()
                                   |
    +------- GateCoincidenceSorterActor ---------------------------------+
    |                              |                                     |
    |                              v                                     |
    |        TemporaryStorage::digis (fCurrentStorage)                   |
    |                              |                                     |
    |                   DetectCoincidences()                             |
    |                              |                                     |
    |                              v                                     |
    |            Coincidence output collection                           |
    |                                                                    |
    |   - - Memory reclamation (ClearProcessedSingles): - -              |
    |   unprocessed digis: fCurrentStorage - -> fFutureStorage,         |
    |   fCurrentStorage cleared, fCurrentStorage <-> fFutureStorage     |
    |   swapped                                                          |
    +--------------------------------------------------------------------+

Not shown above: between ``Ingest()`` and the drain step, the (optional)
thread-synchronization barrier periodically shrinks ``fSortingWindow`` from
the outside, which is what keeps ``fSortedCollectionA``/``fSortedIndicesA``
bounded in the long run (see `Phase 2 — Thread Synchronization Barrier`_).


GateTimeSorter: Design and Threading Model
------------------------------------------

Phase 1 — Ingestion
^^^^^^^^^^^^^^^^^^^

Every call to ``OnEndOfEventAction()`` begins with ``Ingest()``.  If the
calling thread's input collection has no new digis, ``Ingest()`` returns ``false``
and ``OnEndOfEventAction()`` returns immediately — an event with no digis
contributes nothing to the ingestion counter and requires no further work.

Otherwise, under the protection of ``fIngestionMutex``, ``Ingest()``:

1. Iterates over all digis in the calling thread's input collection.
2. Copies each digi into ``fIngestionBufferA`` via a pre-built
   ``GateDigiAttributesFiller``.
3. Updates ``fMaxGlobalTimePerThread[tid]``, a cache-line-padded atomic
   ``double`` (``PaddedAtomicDouble``) indexed by thread ID, to record the
   highest ``GlobalTime`` value seen by this thread so far.
4. If the per-thread maximum actually increased, extends ``fSortingWindow``
   to cover the current spread of ``GlobalTime`` across all threads (see
   `The Sorting Window`_).

The critical section contains a sequential digi copy plus the (rare) sorting
window extension.  Threads therefore block each other for only a very short
time.


Phase 2 — Thread Synchronization Barrier
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``GlobalTime`` divergence between threads is the main driver of memory growth
in ``GateTimeSorter``: ``fSortingWindow`` extends to cover the full spread of
``fMaxGlobalTimePerThread`` (see `The Sorting Window`_), and a wide window
keeps digis buffered in ``fSortedCollectionA``/``fSortedIndicesA`` for longer.
A thread-synchronization barrier bounds this growth by occasionally forcing
threads that have progressed further to wait for the slower ones to catch up,
which shrinks the observed divergence and, in turn, ``fSortingWindow``.

This mechanism must run in only *one* place in the digitizer pipeline — if
two chained actors both maintained a barrier, a thread parked at the
downstream barrier could prevent another thread from ever reaching the
upstream one, causing a deadlock.  It is therefore active only when all of
the following hold, checked by ``ThreadSyncRequired()``:

* the simulation is multi-threaded (``fNumWorkingThreads > 1``);
* it is enabled by the user (``thread_sync_enabled``, default ``true``);
* this instance is the *most upstream* ``GateTimeSorter`` in the pipeline —
  determined by ``IsFirstUpstream()``, which has every constructed
  ``GateTimeSorter`` race to replace the static
  ``sMostUpstreamInstance`` pointer (initially ``nullptr``) with its own
  ``this`` via CAS.  The first instance to ingest a digi wins the race and
  every subsequent call short-circuits via a cached ``fIsFirstUpstream``
  flag.  The destructor resets ``sMostUpstreamInstance`` back to ``nullptr``
  if it still points to the instance being destroyed, so a new simulation run
  can elect a fresh upstream instance.

Each call to ``OnEndOfEventAction()`` (after ``Ingest()``) calls
``SetupBarrierIfNeeded()`` followed by ``WaitAtBarrierIfNeeded()``:

``SetupBarrierIfNeeded()``
    Once ``fSortedIndicesA`` has grown to ``sorting_buffer_size`` digis
    (``fThreadSync.activationThreshold``, default 50 000) since the barrier
    was last released, one thread wins a CAS on ``barrierSetupClaimed``,
    computes the highest ``GlobalTime`` currently reached by any thread
    (``fMaxGlobalTimePerThread``), stores it as ``barrierGlobalTimeTarget``,
    and publishes the barrier with a release store to ``barrierSetupComplete``.

``WaitAtBarrierIfNeeded()``
    Any thread whose own ``fMaxGlobalTimePerThread[tid]`` has already reached
    ``barrierGlobalTimeTarget`` blocks on ``barrierConditionVariable`` until
    every working thread has arrived.  The last thread to arrive resets the
    barrier state (``numThreadsAtBarrier``, ``barrierSetupComplete``,
    ``barrierSetupClaimed``, ``barrierSetupAllowed``), recomputes
    ``fSortingWindow`` from the now much smaller spread of
    ``fMaxGlobalTimePerThread`` — this is what actually lets
    ``Process()`` drain more digis on the next call — advances
    ``barrierGeneration``, and notifies all waiters.  Waiting threads recheck
    their captured ``barrierGeneration`` value against the current one to
    guard against spurious and lost wakeups.

``barrierSetupAllowed`` is only set back to ``true`` once ``Process()`` has
run after a barrier release (see below), which prevents a new barrier from
being set up again at (approximately) the same target before the reduced
``fSortingWindow`` has had a chance to take effect.

At ``OnEndOfRunAction()``, before decrementing ``fNumActiveWorkingThreads``,
the calling thread sets ``barrierBypassed`` and notifies all waiters, so that
any thread still parked at the barrier when the run ends is released instead
of deadlocking against threads that have already left the event loop.


Phase 3 — Sorting and Output
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

After returning from ``Ingest()``, ``OnEndOfEventAction()`` increments the
shared counter ``fNumIngestions`` (a relaxed atomic) and returns early unless
the counter has reached the threshold ``numIngestionsPerProcessCall`` (= 10).
This throttle avoids the overhead of sorting after every single ingestion.

Once the threshold is reached, the thread attempts to become the exclusive
processor by performing a compare-and-swap (CAS) on ``fProcessingOngoing``:

.. code-block:: cpp

    bool expected = false;
    fProcessingOngoing.compare_exchange_strong(
        expected, true,
        std::memory_order_acquire,   // success ordering
        std::memory_order_relaxed);  // failure ordering

If the CAS fails — either because another thread already holds the token or
the preliminary relaxed load showed it was taken — the calling thread simply
returns and continues simulating.  It is never blocked.

If the CAS succeeds, the thread calls ``Process()`` and ``work()``:

.. code-block:: cpp

    Process(); // executes time-sorting logic
    if (ThreadSyncRequired()) {
      // Publish the (now smaller) buffer size and re-allow a new barrier
      // to be set up on a subsequent call.
      fThreadSync.sortedIndicesSize.store(fSortedIndicesA->size(),
                                          std::memory_order_release);
      fThreadSync.barrierSetupAllowed.store(true, std::memory_order_release);
    }
    work();    // actor lambda: ProcessTimeSortedSingles + DetectCoincidences
    fProcessingOngoing.store(false, std::memory_order_release);

Inside ``Process()``:

1. **Buffer swap (under mutex).** ``fIngestionBufferA`` and
   ``fIngestionBufferB`` are pointer-swapped and the newly designated
   ``fIngestionBufferA`` is cleared.  This is the only point in
   ``Process()`` where ``fIngestionMutex`` is held.  After the mutex is
   released, other threads can immediately resume ingesting into the cleared
   buffer, while ``Process()`` owns the data in ``fIngestionBufferB``
   exclusively (see `Exclusive Ownership of fIngestionBufferB After the Swap`_).

2. **Sort.** Digis from ``fIngestionBufferB`` are iterated in arrival order.
   Each digi is appended to ``fSortedCollectionA`` and its (index, time) pair
   is pushed onto the min-heap ``fSortedIndicesA``.  The heap thereby provides
   a globally time-sorted view of all digis ingested so far.

3. **Drain.** Digis are popped from the heap and copied to
   ``fOutputCollection`` as long as::

       fMostRecentTimeArrived - fSortedIndicesA.top().time > fSortingWindow

   This *sorting window guarantee* ensures time-monotonicity in the output
   stream: no future ingestion can produce a digi with a low enough
   ``GlobalTime`` to be inserted before anything already drained.


The Sorting Window
^^^^^^^^^^^^^^^^^^

``GlobalTime`` in the input stream is not guaranteed to increase
monotonically.  Sources of non-monotonicity include:

* the travel time of a secondary particle from its creation point to the
  detector,
* an upstream ``DigitizerBlurringActor`` with ``blur_attribute="GlobalTime"``,
* ``GlobalTime`` divergence between worker threads.

``fSortingWindow`` is the minimum ``GlobalTime`` gap required between the
oldest unsorted digi and the most recently arrived digi before the oldest
digi is considered safe to emit.  A user-specified minimum
``fMinimumSortingWindow`` provides the baseline.  In multi-threaded mode the
window is automatically extended inside ``Ingest()``, whenever the ingesting
thread observes a new maximum ``GlobalTime`` difference across threads:

.. code-block:: text

    fSortingWindow = max(fSortingWindow,
                         fMinimumSortingWindow
                         + max(fMaxGlobalTimePerThread)
                         - min(fMaxGlobalTimePerThread))

A thread that has not ingested any digi yet in the current run counts as
being at the first ``GlobalTime`` ingested in that run (``fFirstGlobalTime``),
not at zero.  The time sorter is created again at each run: counting idle
threads at zero would make the window as long as the start time of the run,
and in the second and later runs nothing would leave the sorter before the
end of the run.

Outside of the barrier, the window grows monotonically and never shrinks, so
a temporary burst of thread divergence leaves a permanent safety margin. The
only place where ``fSortingWindow`` is reduced is the release of the
thread-synchronization barrier (see `Phase 2 — Thread Synchronization Barrier`_),
which recomputes it from the divergence observed *after* threads have caught
up with each other.


End of Run — Flush
^^^^^^^^^^^^^^^^^^

``OnEndOfRunAction()`` first calls ``Ingest()``: the input may hold the
end-of-run batch of an upstream time-sorting actor (see below).  It then
atomically decrements ``fNumActiveWorkingThreads``.
The thread that takes the counter to zero is the last active worker; it calls
``Process()`` and ``Flush()``, which drains all remaining digis from
``fSortedIndicesA`` into ``fOutputCollection`` without applying the sorting
window, since no further digis will arrive.
It then calls ``lastThreadWork()``.  Every thread subsequently calls
``anyThreadWork()``.  Since every thread ingests before it decrements the
counter, the last thread sorts the end-of-run batch with all other digis.

End-of-Run Batch
^^^^^^^^^^^^^^^^

The digis released by ``Flush()`` appear in the output collection of the
actor during ``EndOfRunAction``, on the last thread, when no more
``EndOfEventAction`` will be called.  The downstream actors process them as
one more event, in their own ``EndOfRunAction``:

* each digitizer actor first marks the start of the batch in its output
  collection (``SetBeginOfEventIndex()``), then processes the new digis of its
  input, as in ``EndOfEventAction`` (``GateVDigitizerWithOutputActor``,
  energy windows, projection);
* a time-sorting actor (pileup, dead time, coincidence sorter) ingests them
  in ``OnEndOfRunAction()``;
* the output collections are not cleared at the end of the run, so that the
  next actor can read the batch.  They are written (or cleared) at the next
  event, or in ``EndOfSimulationWorkerAction`` for the last run.

Without an upstream time-sorting actor, the batch is empty.  The actors are
called in the order they were added, so every actor runs after the actor
that produces its input.


Correctness of the Lock-Free Processing Path
---------------------------------------------

After the buffer swap inside ``Process()``, the remainder of that function
reads and writes ``fIngestionBufferB``, ``fSortedCollectionA``,
``fSortedIndicesA``, ``fOutputCollection``, ``fMostRecentTimeArrived``,
and ``fMostRecentTimeDeparted``
**without holding any mutex**, and reads ``fSortingWindow`` via an atomic
load (``fSortingWindow`` is ``std::atomic<double>`` because ``Ingest()``
and the thread-synchronization barrier both write to it concurrently).  This
section explains why that is safe.  The thread-synchronization barrier itself
does use blocking primitives (a mutex and a condition variable); its
thread-safety is discussed separately in
`Thread-Safety of the Synchronization Barrier`_.


Exclusive Ownership of ``fIngestionBufferB`` After the Swap
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``Process()`` is the only function that swaps ``fIngestionBufferA`` and
``fIngestionBufferB``.  After the swap (performed under ``fIngestionMutex``):

* ``fIngestionBufferA`` now points to the previously empty buffer.  All
  subsequent ``Ingest()`` calls will write there, because ``Ingest()`` looks
  up its filler using the *current pointer value* of ``fIngestionBufferA`` as
  the map key — the lookup therefore automatically redirects to the newly
  designated ingestion buffer.
* ``fIngestionBufferB`` now points to the buffer that held the accumulated
  digis.  No other code path writes to this buffer until the *next* call to
  ``Process()``.

The mutex release inside ``Process()`` happens-before the mutex acquire inside
the next ``Ingest()`` call, guaranteeing that every subsequent ``Ingest()``
observes the post-swap pointer values and writes into the correct buffer.


Serialisation of ``Process()`` Invocations
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

The CAS on ``fProcessingOngoing`` acts as a lightweight, spinless critical
section around the body of ``Process()``:

* The **acquire** ordering on a successful CAS establishes a happens-before
  relationship with the **release** store at the end of the *previous*
  ``Process()`` invocation.  All writes made by that invocation to
  ``fSortedCollectionA``, ``fSortedIndicesA``, ``fOutputCollection``,
  ``fMostRecentTimeArrived``, and ``fMostRecentTimeDeparted``
  are therefore visible to the current invocation, even though no mutex guards
  those fields directly.  (``fSortingWindow`` is excluded from this list
  because it is an atomic written by ``Ingest()`` independently of the CAS.)
* The **release** store at the end of ``Process()`` makes all writes of the
  current invocation visible to the next thread that successfully acquires the
  token.

Because the CAS is an atomic read-modify-write, at most one thread can succeed
at a time, so all ``Process()`` invocations are globally serialised.

The actor lambda (``ProcessTimeSortedSingles`` and ``DetectCoincidences``) is
also serialised by this mechanism, because it is only ever called from within
the CAS-protected block.  The actor-side fields ``fCurrentStorage``,
``fFutureStorage``, and ``fIterPosition`` are therefore safe to access without
additional synchronisation.


Non-Processing Threads Are Never Blocked
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A thread that fails the CAS returns from ``OnEndOfEventAction()``
and continues simulating without ever waiting on a lock or spinning.  The
entire fast path (ingestion counter increment → preliminary flag check → CAS
attempt → early return) is **wait-free**: it completes in a bounded number of
steps regardless of contention.


Visibility of ``fMaxGlobalTimePerThread``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``fMaxGlobalTimePerThread`` is an array of ``PaddedAtomicDouble`` values, each
padded to one cache-line (64 bytes) to prevent false sharing.  Each thread
writes only to its own element inside ``Ingest()``.  ``Ingest()`` also reads
all elements (under ``fIngestionMutex``) to compute the sorting window
extension.

Concurrent access is safe because:

* **Per-thread ownership of writes.** Each element is written by exactly one
  thread (its owner), so there are no write-write races.
* **Read ordering for window extension.** The reads of all elements in
  ``Ingest()`` happen under ``fIngestionMutex``, which serialises concurrent
  ``Ingest()`` calls.  The resulting ``fSortingWindow`` update is an atomic
  store, immediately visible to any subsequent atomic load in ``Process()``.


Thread-Safety of the Synchronization Barrier
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Unlike the rest of ``GateTimeSorter``, the barrier (see
`Phase 2 — Thread Synchronization Barrier`_) genuinely blocks threads using a
mutex and a condition variable.  This is acceptable because it only runs in
the single, most-upstream ``GateTimeSorter`` instance and only after a large
number of digis has accumulated, so it is far off the per-event hot path.

* **Upstream election.** ``sMostUpstreamInstance`` is a
  ``std::atomic<GateTimeSorter *>``, initialised to ``nullptr``.  Every
  instance's first call to ``IsFirstUpstream()`` races to CAS it from
  ``nullptr`` to ``this``; the winner caches the result in
  ``fIsFirstUpstream`` so later calls avoid the atomic entirely. The
  destructor CASes the pointer back from ``this`` to ``nullptr``, but only if
  it still holds this instance's address — protecting against a later
  instance having already claimed the slot for a subsequent run.
* **Single barrier setup per cycle.** ``barrierSetupClaimed`` is a
  compare-and-swap gate: only the thread that flips it from ``false`` to
  ``true`` computes ``barrierGlobalTimeTarget`` and publishes the barrier.
  The release store to ``barrierSetupComplete`` happens after the target is
  written, and every thread reads ``barrierSetupComplete`` with acquire
  ordering before reading the target, so the target is always seen correctly
  once the barrier is visible.
* **No lost or spurious wakeups.** Waiting threads capture the current
  ``barrierGeneration`` before parking and re-check it inside the condition
  variable's predicate. Because the last thread to arrive increments
  ``barrierGeneration`` under the same mutex used for waiting, a wakeup is
  only acted upon once the generation has actually advanced (or the run has
  ended, see below), which rules out both premature wakeups and wakeups lost
  between the predicate check and the call to ``wait()``.
* **No deadlock at end of run.** ``OnEndOfRunAction()`` sets
  ``barrierBypassed`` and notifies all waiters before any thread decrements
  ``fNumActiveWorkingThreads``. Waiting threads also wake up when
  ``barrierBypassed`` becomes true, so a thread that reaches the barrier for
  the last time it will ever call ``OnEndOfEventAction()`` cannot be left
  parked forever.


GateCoincidenceSorterActor: Consuming the Sorted Stream
-------------------------------------------------------

``BeginOfRunActionMasterThread`` creates and configures a ``GateTimeSorter``
(sorting window = ``fSortingTime``) and two ``TemporaryStorage`` objects
(``fCurrentStorage`` and ``fFutureStorage``).  Each ``TemporaryStorage`` holds
a ``GateDigiCollection`` of time-sorted singles together with the
``GlobalTime`` of the earliest and latest digi it currently contains.  It also
forwards the user-facing ``thread_sync_enabled`` and ``sorting_buffer_size``
parameters to the time sorter via ``SetThreadSyncEnabled()`` and
``SetBufferThreadSyncThreshold()`` (see
`Phase 2 — Thread Synchronization Barrier`_).  ``GateDigitizerDeadTimeActor``
and ``GateDigitizerPileupActor`` expose the same two parameters and wire them
up identically for their own ``GateTimeSorter`` instance.

At each ``EndOfEventAction``, the actor passes a lambda to
``fTimeSorter->OnEndOfEventAction()``.  When the time sorter decides that the
current thread should do processing, the lambda executes two steps:

**ProcessTimeSortedSingles()**
    Iterates over the new digis in ``fOutputCollection`` using
    ``fTimeSorter->OutputIterator()`` (which tracks the position of the last
    processed digi) and appends each digi to ``fCurrentStorage->digis``,
    updating ``earliestTime`` and ``latestTime``.  ``MarkOutputAsProcessed()``
    then advances the iterator so the same digis are not revisited.

**DetectCoincidences()**
    Scans ``fCurrentStorage->digis`` starting at ``fIterPosition`` (the first
    not-yet-processed single).  For each *opening single* at index ``i0`` with
    time ``t0`` it searches forward for singles whose ``GlobalTime`` falls in
    the coincidence window::

        [t0 + fWindowOffset,  t0 + fWindowOffset + fWindowSize]

    and whose detector volume (at depth ``fGroupVolumeDepth``) differs from
    that of the opening single.  Accepted coincidence pairs, after applying the
    configured ``MultiplesPolicy``, are written to the coincidence output
    collection.

    The outer loop terminates once the ``GlobalTime`` span currently held in
    ``fCurrentStorage`` is too small to guarantee that all possible coincidence
    partners of the current opening single have been seen — i.e., when::

        latestTime - earliestTime <= fWindowSize + fWindowOffset

    This condition ensures that ``DetectCoincidences()`` never emits a
    coincidence that is later found to be incomplete due to a missing single
    that had not yet arrived.

At ``EndOfRunAction``, ``OnEndOfRunAction`` ensures ``Flush()`` is called by
the last remaining thread.  The last-thread lambda then calls
``ProcessTimeSortedSingles`` followed by ``DetectCoincidences(true)`` (the
``lastCall = true`` argument relaxes the termination condition to drain all
remaining singles).


Thread Lifecycle Summary
------------------------

.. list-table::
   :header-rows: 1
   :widths: 28 18 54

   * - Simulation phase
     - Thread
     - Actions and synchronisation
   * - ``BeginOfRunActionMasterThread``
     - Master only
     - Creates ``GateTimeSorter`` and ``TemporaryStorage`` A/B.  No mutex.
   * - ``EndOfEventAction``
     - All workers
     - ``Ingest()`` — acquires ``fIngestionMutex`` briefly (copy, atomic store
       to per-thread max, occasional ``fSortingWindow`` extension).  Returns
       early if no digis.  If this is the most-upstream, multi-threaded,
       thread-sync-enabled time sorter: ``SetupBarrierIfNeeded()`` /
       ``WaitAtBarrierIfNeeded()`` — one thread may configure the barrier
       (CAS), then any thread that has reached the target ``GlobalTime`` may
       block on a condition variable until all threads have arrived.
       Otherwise increment ``fNumIngestions`` (relaxed atomic).  If threshold
       reached: attempt CAS on ``fProcessingOngoing`` (atomic, non-blocking).
       If CAS succeeds: ``Process()`` — acquires ``fIngestionMutex`` for
       buffer swap only, then fully lock-free — followed by actor lambda
       (lock-free).
   * - ``EndOfRunAction``
     - All workers
     - ``Ingest()`` of the end-of-run batch of the upstream actor (if any).
       If thread sync is active: set ``barrierBypassed`` and notify all
       waiters, so no thread remains parked at the barrier.
       Decrement ``fNumActiveWorkingThreads`` (atomic).  Last thread:
       ``Process()`` then ``Flush()`` (both single-threaded at this point)
       then ``lastThreadWork()``.
       All threads: ``anyThreadWork()``.
