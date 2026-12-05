/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVActor.h"
#include "GateActorManager.h"
#include "GateHelpers.h"
#include "GateHelpersDict.h"
#include "GateMultiFunctionalDetector.h"
#include "GateSourceManager.h"
#include "digitizer/GateDigiCollection.h"
#include <G4LogicalVolumeStore.hh>
#include <G4RunManager.hh>
#include <G4SDManager.hh>
#include <G4VTouchable.hh>
#include <algorithm>
#include <unordered_set>

GateVActor::GateVActor(py::dict &user_info, bool MT_ready)
    : G4VPrimitiveScorer(DictGetStr(user_info, "name")) {
  // register this actor to the global list of actors
  fMultiThreadReady = MT_ready;
  fSourceManager = nullptr;
  fWriteToDisk = false;
  fFilter = nullptr;
}

GateVActor::~GateVActor() = default;

bool &GateVActor::HitInEventFlag() {
  static G4ThreadLocal bool flag = true;
  return flag;
}

void GateVActor::InitializeCpp() {
  GateActorManager::AddActor(this);
  // Complain if the actor is not (yet) ready for multi-threading
  if (!fMultiThreadReady && G4Threading::IsMultithreadedApplication()) {
    std::ostringstream oss;
    oss << "Sorry, the actor '" << GetName()
        << "' cannot (yet) be used in multi-threads mode. ";
    Fatal(oss.str());
  }
};

void GateVActor::SetMotherAttachedToVolumeName(
    const std::string &attachedToVolumeName) {
  fAttachedToVolumeMotherName = attachedToVolumeName;
}

void GateVActor::ClearAttachedPhysicalVolumes() {
  auto &l = fThreadLocalAttachedData.Get();
  l.attachedPhysicalVolumes.clear();
  l.attachedToWorld = false;
}

void GateVActor::AddAttachedPhysicalVolume(G4VPhysicalVolume *attachedVolume) {
  if (attachedVolume == nullptr) {
    Fatal("Cannot register a null attached physical volume.");
  }
  auto &pvs = fThreadLocalAttachedData.Get().attachedPhysicalVolumes;
  if (std::find(pvs.begin(), pvs.end(), attachedVolume) == pvs.end())
    pvs.push_back(attachedVolume);
}

void GateVActor::SetAttachedToWorldFlag(bool b) {
  fThreadLocalAttachedData.Get().attachedToWorld = b;
}

void GateVActor::InitializeUserInfo(py::dict &user_info) {
  fAttachedToVolumeName = DictGetStr(user_info, "attached_to");
  fActorName = DictGetStr(user_info, "name");
}

void GateVActor::AddActorOutputInfo(const std::string &outputName) {
  ActorOutputInfo_t aInfo;
  aInfo.outputName = outputName;
  fActorOutputInfos[outputName] = aInfo;
}

void GateVActor::SetOutputPath(const std::string &outputName,
                               const std::string &outputPath) {
  fActorOutputInfos[outputName].outputPath = outputPath;
}

std::string GateVActor::GetOutputPath(std::string outputName) const {
  try {
    ActorOutputInfo_t aInfo;
    aInfo = fActorOutputInfos.at(outputName);
    return aInfo.outputPath;
  } catch (std::out_of_range &) {
    std::ostringstream msg;
    msg << "(GetOutputPath) No actor output with the name " << outputName
        << " exists, attached to " << fAttachedToVolumeName << " " << GetName();
    Fatal(msg.str());
  }
  return ""; // to avoid warning
}

void GateVActor::AddOutputTreeName(const std::string &outputName,
                                   const std::string &treeName) {
  auto &treeNames = fActorOutputInfos[outputName].treeNames;
  if (std::find(treeNames.begin(), treeNames.end(), treeName) ==
      treeNames.end()) {
    treeNames.push_back(treeName);
  }
}

std::vector<std::string>
GateVActor::GetOutputTreeNames(std::string outputName) const {
  try {
    ActorOutputInfo_t aInfo;
    aInfo = fActorOutputInfos.at(outputName);
    return aInfo.treeNames;
  } catch (std::out_of_range &) {
    std::ostringstream msg;
    msg << "(GetOutputTreeNames) No actor output with the name " << outputName
        << " exists, attached to " << fAttachedToVolumeName << " " << GetName();
    Fatal(msg.str());
  }
  return {}; // to avoid warning
}

void GateVActor::AddOutputTreeInfo(const std::string &outputName,
                                   const GateDigiCollection *digiCollection) {
  if (digiCollection == nullptr) {
    Fatal("Cannot register ROOT output tree info from a null digi collection.");
  }
  AddOutputTreeName(outputName, digiCollection->GetName());
  fActorOutputInfos[outputName].treeBranchTypes[digiCollection->GetName()] =
      digiCollection->GetRootBranchTypes();
}

std::map<std::string, std::map<std::string, std::string>>
GateVActor::GetOutputTreeInfo(std::string outputName) const {
  try {
    ActorOutputInfo_t aInfo;
    aInfo = fActorOutputInfos.at(outputName);
    return aInfo.treeBranchTypes;
  } catch (std::out_of_range &) {
    std::ostringstream msg;
    msg << "(GetOutputTreeInfo) No actor output with the name " << outputName
        << " exists, attached to " << fAttachedToVolumeName << " " << GetName();
    Fatal(msg.str());
  }
  return {};
}

void GateVActor::SetWriteToDisk(const std::string &outputName,
                                const bool writeToDisk) {
  fActorOutputInfos[outputName].writeToDisk = writeToDisk;
}

bool GateVActor::GetWriteToDisk(std::string outputName) const {
  try {
    ActorOutputInfo_t aInfo;
    aInfo = fActorOutputInfos.at(outputName);
    return aInfo.writeToDisk;
  } catch (std::out_of_range &) {
    std::ostringstream msg;
    msg << "(GetWriteToDisk) No actor output with the name " << outputName
        << " exists exists in actor " << GetName() << " attached to "
        << fAttachedToVolumeName << ".";
    Fatal(msg.str());
  }
  return ""; // to avoid warning
}

void GateVActor::AddActions(std::set<std::string> &actions) {
  fActions.insert(actions.begin(), actions.end());
}

bool GateVActor::HasAction(const std::string &action) {
  return fActions.find(action) != fActions.end();
};

bool GateVActor::IsSensitiveDetector() { return HasAction("SteppingAction"); };

void GateVActor::PreUserTrackingAction(const G4Track *track) {}

void GateVActor::PostUserTrackingAction(const G4Track *track) {}

G4bool GateVActor::ProcessHits(G4Step *step, G4TouchableHistory *) {
  /*
   In the G4 docs:

   "The second argument is a G4TouchableHistory object for the Readout geometry
   described in the next section. The second argument is NULL if Readout
   geometry is not assigned to this sensitive detector. In this method, one or
   more G4VHit objects should be constructed if the current step is meaningful
   for your detector."

   "The second argument of FillHits() method, i.e. G4TouchableHistory, is
   obsolete and not used. If user needs to define an artificial second geometry,
   use Parallel Geometries."

    => so we decide to simplify and remove "touchable" in the following.
   */
  // Must be done for every step, even the ones rejected by the filter
  if (fTrackAttachedVolumeCrossing)
    UpdateAttachedVolumeCrossing(step);
  if (fFilter != nullptr) {
    if (!fFilter->Accept(step))
      return true;
  }
  SteppingAction(step);
  return true;
}

void GateVActor::RegisterSD(G4LogicalVolume *lv) {
  // Look is a SD already exist for this LV
  const auto currentSD = lv->GetSensitiveDetector();
  GateMultiFunctionalDetector *mfd;
  if (!currentSD) {
    // This is the first time a SD is set to this LV
    const auto f = new GateMultiFunctionalDetector("mfd_" + lv->GetName());
    G4SDManager::GetSDMpointer()->AddNewDetector(f);
    lv->SetSensitiveDetector(f);
    mfd = f;
  } else {
    // A SD already exist, we reused it
    mfd = dynamic_cast<GateMultiFunctionalDetector *>(currentSD);
    for (auto i = 0; i < mfd->GetNumberOfPrimitives(); i++) {
      if (mfd->GetPrimitive(i)->GetName() == GetName()) {
        // In that case the actor is already registered, we skip to avoid
        // G4 exception. It happens when the LogVol has several PhysVol
        // (repeater)
        return;
      }
    }
  }
  // Register the actor to the GateMultiFunctionalDetector
  mfd->RegisterPrimitive(this);
}

void GateVActor::ShareSD(G4LogicalVolume *from_lv, G4LogicalVolume *to_lv) {
  to_lv->SetSensitiveDetector(from_lv->GetSensitiveDetector());
}

void GateVActor::SetSourceManager(GateSourceManager *s) { fSourceManager = s; }

bool GateVActor::IsStepEnteringVolume(
    const G4Step *step,
    const std::unordered_set<const G4LogicalVolume *> &volumes) {
  // empty list ? do nothing
  if (volumes.empty())
    return false;

  // If the pre step is NOT at a volume boundary, return False
  if (step->GetPostStepPoint()->GetStepStatus() != fGeomBoundary)
    return false;

  // Check it the entering volume (post step) is in the list of volumes.
  const auto *vol =
      step->GetPostStepPoint()->GetTouchable()->GetVolume()->GetLogicalVolume();
  return volumes.count(vol) > 0;
}

// True if the touchable 'other' is inside the same copy of the volume found
// at depth 'depth' of the touchable 't': same physical volumes and same
// copy/replica numbers from the world down to this volume.
static bool IsInSameVolumeCopy(const G4VTouchable *t, const int depth,
                               const G4VTouchable *other) {
  if (other == nullptr || other->GetVolume() == nullptr)
    return false;
  // level of the volume counted from the world (world = 0)
  const int level = t->GetHistoryDepth() - depth;
  const int otherDepth = other->GetHistoryDepth() - level;
  if (otherDepth < 0)
    return false;
  for (int k = 0; k <= level; k++) {
    if (t->GetVolume(depth + k) != other->GetVolume(otherDepth + k))
      return false;
    if (t->GetReplicaNumber(depth + k) !=
        other->GetReplicaNumber(otherDepth + k))
      return false;
  }
  return true;
}

bool GateVActor::IsStepExitingAttachedVolume(const G4Step *step) const {
  // If the post step is world boundary: exiting
  if (step->GetPostStepPoint()->GetStepStatus() == fWorldBoundary)
    return true;

  // If the post step is not on a boundary: not exiting
  if (step->GetPostStepPoint()->GetStepStatus() != fGeomBoundary)
    return false;

  // step->IsLastStepInVolume() and a comparison of the pre/post physical
  // volumes cannot be used here: the pre step volume is often a daughter of
  // the attached volume (e.g. a voxel of an image), and the post step volume
  // may be a sibling or any other volume. We therefore check, for each
  // attached volume found in the pre step touchable history, that the post
  // step is no longer inside this same copy of the volume.
  const auto &l = fThreadLocalAttachedData.Get();
  if (l.attachedPhysicalVolumes.empty()) {
    // Attached to the world only: exiting is the world boundary (see above)
    if (l.attachedToWorld)
      return false;
    Fatal("Cannot use IsStepExitingAttachedVolume because no attached "
          "physical volumes were configured.");
  }

  const auto *preT = step->GetPreStepPoint()->GetTouchable();
  const auto *postT = step->GetPostStepPoint()->GetTouchable();
  const auto &pvs = l.attachedPhysicalVolumes;
  for (int d = 0; d <= preT->GetHistoryDepth(); d++) {
    const auto *pv = preT->GetVolume(d);
    if (std::find(pvs.begin(), pvs.end(), pv) == pvs.end())
      continue;
    if (!IsInSameVolumeCopy(preT, d, postT))
      return true;
  }
  return false;
}

void GateVActor::UpdateAttachedVolumeCrossing(const G4Step *step) const {
  auto &l = fThreadLocalAttachedData.Get();
  // A new track has not been seen inside the volume yet
  const auto *event = G4RunManager::GetRunManager()->GetCurrentEvent();
  const G4int eventID = event != nullptr ? event->GetEventID() : -1;
  const G4int trackID = step->GetTrack()->GetTrackID();
  if (eventID != l.eventID || trackID != l.trackID) {
    l.eventID = eventID;
    l.trackID = trackID;
    l.insideAttachedVolume = false;
  }
  // Entering: the pre step is on a boundary and the track was not inside the
  // attached volume. A boundary between two parts of the volume (voxels,
  // daughters) is not entering: the track was already inside. A track created
  // inside the volume does not start on a boundary.
  l.entering = step->GetPreStepPoint()->GetStepStatus() == fGeomBoundary &&
               !l.insideAttachedVolume;
  // Exiting: the post step is no longer in the attached volume
  l.exiting = IsStepExitingAttachedVolume(step);
  l.insideAttachedVolume = !l.exiting;
}

bool GateVActor::IsCurrentStepEnteringAttachedVolume() const {
  return fThreadLocalAttachedData.Get().entering;
}

bool GateVActor::IsCurrentStepExitingAttachedVolume() const {
  return fThreadLocalAttachedData.Get().exiting;
}
