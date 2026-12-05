/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateVActor_h
#define GateVActor_h

#include "filters/GateVFilter.h"
#include <G4Cache.hh>
#include <G4Event.hh>
#include <G4Run.hh>
#include <G4VPrimitiveScorer.hh>
#include <pybind11/stl.h>
#include <vector>

namespace py = pybind11;

class GateSourceManager;
class G4VPhysicalVolume;
class GateDigiCollection;

class GateVActor : public G4VPrimitiveScorer {

public:
  explicit GateVActor(py::dict &user_info, bool MT_ready = false);

  ~GateVActor() override;

  virtual void AddActions(std::set<std::string> &actions);

  // Called at initialisation
  virtual void InitializeCpp();

  // get user input parameters from python side
  virtual void InitializeUserInfo(py::dict &user_info);

  // Used to add a callback to a given volume.
  // Every step in this volume will trigger a SteppingAction
  void RegisterSD(G4LogicalVolume *lv);

  // Set the SD of from_lv on to_lv: one SD shared by all the LVs with the
  // same actors (fewer SDs to call at each event).
  static void ShareSD(G4LogicalVolume *from_lv, G4LogicalVolume *to_lv);

  bool HasAction(const std::string &);

  bool IsSensitiveDetector();

  // Called when the simulation start (master thread only)
  virtual void StartSimulationAction() {}

  // Called when the simulation end (master thread only)
  virtual void EndSimulationAction() {}

  // Call when the python actor is closed
  virtual void Close() {}

  // Called by Geant4 every hit. Call SteppingAction and return True
  // Take care about the filter
  G4bool ProcessHits(G4Step *, G4TouchableHistory *) override;

  /*
   ************ WARNING ************

   * In multi-thread mode, there is (for the moment) a single actor object
   shared
   * by all threads. It means it is **required** to use mutex when modifying a
   * local variable. An alternative is to set all thread modifiable variables in
   * a thread_local structure with G4Cache<my_struct> (see for example in
   * G4SingleParticleSource). And merge at the end. (see
   * GateSimulationStatisticsActor). The second should be faster, but I did not
   * really test.
   *
   * Another alternative is to use G4VAccumulable (not fully clear how/when to
   * call Merge() however).
   *
   * Last alternative -> change python side to create one actor for each thread.
   * It takes more memory, but could be potentially faster (no lock).
   *
   * ... We left this as exercise for the reader ;)
   *
   */

  // Called by every worker when the simulation is about to end
  // (after last run)
  virtual void EndOfSimulationWorkerAction(const G4Run * /*lastRun*/) {}

  // Called every time a Run starts (all threads)
  virtual void BeginOfRunAction(const G4Run * /*run*/) {}

  // Called every time a Run starts (only the master thread)
  virtual void BeginOfRunActionMasterThread(int run_id) {}

  virtual int EndOfRunActionMasterThread(int run_id) { return 0; }

  // Called every time a Run ends (all threads)
  virtual void EndOfRunAction(const G4Run * /*run*/) {}

  // Called every time an Event starts (all threads)
  virtual void BeginOfEventAction(const G4Event * /*event*/) {}

  // Called every time an Event ends (all threads)
  virtual void EndOfEventAction(const G4Event * /*event*/) {}

  // Called every time a Track starts (even if not in the volume attached to
  // this actor)
  virtual void PreUserTrackingAction(const G4Track *track);

  // Called every time a Track ends
  virtual void PostUserTrackingAction(const G4Track *track);

  // Called when the track stack reaches a new stage.
  virtual void NewStage() {}

  // Called every FillHits, should be overloaded
  virtual void SteppingAction(G4Step *) {}

  void SetOutputPath(const std::string &outputName,
                     const std::string &outputPath);

  std::string GetOutputPath(std::string outputName) const;

  // FIXME: ROOT-specific bookkeeping currently lives in GateVActor as a
  // pragmatic bridge for Python-side metadata capture and merge support. Long
  // term, move this responsibility into a dedicated ROOT/output handler that
  // can digest digi collections and own tree/schema/file metadata without
  // baking backend-specific state into the generic actor base.
  void AddOutputTreeName(const std::string &outputName,
                         const std::string &treeName);

  std::vector<std::string> GetOutputTreeNames(std::string outputName) const;

  void AddOutputTreeInfo(const std::string &outputName,
                         const GateDigiCollection *digiCollection);

  std::map<std::string, std::map<std::string, std::string>>
  GetOutputTreeInfo(std::string outputName) const;

  void SetWriteToDisk(const std::string &outputName, bool writeToDisk);

  bool GetWriteToDisk(std::string outputName) const;

  void AddActorOutputInfo(const std::string &outputName);

  static bool IsStepEnteringVolume(
      const G4Step *step,
      const std::unordered_set<const G4LogicalVolume *> &volumes);

  bool IsStepExitingAttachedVolume(const G4Step *step) const;

  // Entering/exiting the attached volume for the current step. Only computed
  // when fTrackAttachedVolumeCrossing is true (set by the actors that need
  // it), for every step in the volume, before the filter.
  bool IsCurrentStepEnteringAttachedVolume() const;
  bool IsCurrentStepExitingAttachedVolume() const;
  void UpdateAttachedVolumeCrossing(const G4Step *step) const;
  bool fTrackAttachedVolumeCrossing = false;

  inline static std::string fOutputNameRoot = "root_output";

  struct ActorOutputInfo {
    std::string outputName = "";
    std::string outputPath = "";
    std::vector<std::string> treeNames;
    std::map<std::string, std::map<std::string, std::string>> treeBranchTypes;
    bool writeToDisk = false;
  };

  typedef ActorOutputInfo ActorOutputInfo_t;

  std::map<std::string, ActorOutputInfo_t> fActorOutputInfos;

  struct threadLocalAttachedT {
    // physical volumes of the attached volume(s), used to detect exiting steps
    std::vector<const G4VPhysicalVolume *> attachedPhysicalVolumes;
    // true if the actor is attached to a world (exiting = world boundary)
    bool attachedToWorld = false;
    // the current track (event and track IDs) and if it is inside the
    // attached volume (its last step in the volume did not exit it)
    G4int eventID = -1;
    G4int trackID = -1;
    bool insideAttachedVolume = false;
    // the current step enters / exits the attached volume
    bool entering = false;
    bool exiting = false;
  };

  void SetSourceManager(GateSourceManager *s);

  void SetMotherAttachedToVolumeName(const std::string &attachedToVolumeName);
  void ClearAttachedPhysicalVolumes();
  void AddAttachedPhysicalVolume(G4VPhysicalVolume *attachedVolume);
  void SetAttachedToWorldFlag(bool b);

  // List of actions (set to trigger some actions)
  // Can be set either on cpp or py side
  std::set<std::string> fActions;

  // Per-event actions when the event has no digitizer hit. Most events of a
  // detector simulation never reach the detector, but each digitizer actor
  // is called at the start and end of every event.
  enum EventActionsPolicy {
    // always called (default)
    kAlwaysCallEventActions,
    // Begin/EndOfEventAction only process the digi of the current event:
    // they do nothing when there is no hit, so they may be skipped (default
    // of GateVDigitizerWithOutputActor)
    kSkipEventActionsWithoutHit,
    // keeps digi across events (time sorting, pileup, dead time...): may
    // output digi in an event without hit, so no actor may be skipped
    kKeepsDigiAcrossEvents
  };
  EventActionsPolicy fEventActionsPolicy = kAlwaysCallEventActions;

  // Per-thread flag: set when a hits collection actor gets a step (a hit may
  // be created); read and reset by GateEventAction at the start of each
  // event; set at the start of each run.
  static bool &HitInEventFlag();

  // Name of the mother volume (logical volume)
  std::string fAttachedToVolumeName;
  std::string fAttachedToVolumeMotherName;
  mutable G4Cache<threadLocalAttachedT> fThreadLocalAttachedData;

  // Pointer to the filter
  GateVFilter *fFilter;

  // Is this actor ok for multi-thread?
  bool fMultiThreadReady;

  // Name of the actor
  std::string fActorName;

  // Should this actor write to disk?
  bool fWriteToDisk;

  GateSourceManager *fSourceManager;
};

#endif // GateVActor_h
