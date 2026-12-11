/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateSplitCopyIDAttribute.h"
#include "digitizer/GateDigiAttributeManager.h"

namespace {
// Value of a copy marked by MarkNewCopy, before it is tracked
constexpr int kNewCopy = -1;
} // namespace

GateSplitCopyIDAttribute::GateSplitCopyIDAttribute(py::dict &user_info)
    : GateVAuxiliaryAttribute(user_info) {
  fDigiAttributeType = 'I';
  fActions.insert("PreUserTrackingAction");
  fActions.insert("SteppingAction");
}

void GateSplitCopyIDAttribute::InitializeCpp() {
  GateVAuxiliaryAttribute::InitializeCpp();
  auto fill = [=](GateVDigiAttribute *att, G4Step *step) {
    att->FillIValue(GetIValue(step));
  };
  auto *manager = GateDigiAttributeManager::GetInstance();
  manager->DefineDigiAttribute(fName, fDigiAttributeType, fill);
}

int GateSplitCopyIDAttribute::GetCopyID(const G4Track *track) const {
  return GetStoredTrackDataValue<GateIntTrackData, int>(track, 0);
}

int GateSplitCopyIDAttribute::GetIValue(const G4Step *step) const {
  if (step == nullptr)
    return 0;
  return GetCopyID(step->GetTrack());
}

void GateSplitCopyIDAttribute::MarkNewCopy(const G4Track *track) const {
  SetStoredTrackDataValue<GateIntTrackData, int>(track, kNewCopy);
}

void GateSplitCopyIDAttribute::PreUserTrackingAction(const G4Track *track) {
  // A new copy: its lineage is identified by its TrackID (known now)
  if (GetCopyID(track) == kNewCopy)
    SetStoredTrackDataValue<GateIntTrackData, int>(track, track->GetTrackID());
}

void GateSplitCopyIDAttribute::SteppingAction(const G4Step *step) {
  // The secondaries of a copy belong to its lineage. A secondary that already
  // has a value (a new copy marked in this step) keeps it.
  const int id = GetCopyID(step->GetTrack());
  if (id == 0)
    return;
  const auto *secondaries = step->GetSecondaryInCurrentStep();
  if (secondaries == nullptr)
    return;
  for (const auto *secondary : *secondaries) {
    if (GetTrackData<GateIntTrackData>(secondary) == nullptr)
      SetStoredTrackDataValue<GateIntTrackData, int>(secondary, id);
  }
}
