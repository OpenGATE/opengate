/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeEntrySplittingActor.h"
#include "../GateHelpersDict.h"
#include "../GateSplitCopyIDAttribute.h"
#include <G4LogicalVolumeStore.hh>
#include <G4ParticleTable.hh>
#include <functional>

GateVolumeEntrySplittingActor::GateVolumeEntrySplittingActor(
    py::dict &user_info)
    : GateVActor(user_info, true) {}

void GateVolumeEntrySplittingActor::InitializeUserInfo(py::dict &user_info) {
  GateVActor::InitializeUserInfo(user_info);
  fSplitVolumeNames = DictGetVecStr(user_info, "split_volumes");
  fParticleNames = DictGetVecStr(user_info, "particles");
  fCopyIDAttributeName = DictGetStr(user_info, "copy_id_attribute");
  fSplittingFactor = DictGetInt(user_info, "splitting_factor");
  fMinEnergy = DictGetDouble(user_info, "min_energy");
  fMaxEnergy = DictGetDouble(user_info, "max_energy");
  if (fSplittingFactor < 1)
    Fatal("VolumeEntrySplittingActor '" + fActorName +
          "': splitting_factor must be >= 1");
  if (fSplitVolumeNames.empty())
    Fatal("VolumeEntrySplittingActor '" + fActorName +
          "': split_volumes is empty");
}

void GateVolumeEntrySplittingActor::StartSimulationAction() {
  fNumberOfSplitParticles = 0;

  // The split volumes and all their daughters
  fSplitVolumes.clear();
  std::function<void(const G4LogicalVolume *)> add =
      [&](const G4LogicalVolume *lv) {
        if (fSplitVolumes.count(lv) > 0)
          return;
        fSplitVolumes.insert(lv);
        for (size_t i = 0; i < lv->GetNoDaughters(); i++)
          add(lv->GetDaughter(i)->GetLogicalVolume());
      };
  for (const auto &name : fSplitVolumeNames) {
    const auto *lv = G4LogicalVolumeStore::GetInstance()->GetVolume(name);
    if (lv == nullptr)
      Fatal("VolumeEntrySplittingActor '" + fActorName +
            "': cannot find the volume '" + name + "'");
    add(lv);
  }

  // The particles to split (empty: all)
  fParticles.clear();
  for (const auto &name : fParticleNames) {
    if (name == "all") {
      fParticles.clear();
      break;
    }
    const auto *p = G4ParticleTable::GetParticleTable()->FindParticle(name);
    if (p == nullptr)
      Fatal("VolumeEntrySplittingActor '" + fActorName +
            "': unknown particle '" + name + "'");
    fParticles.insert(p);
  }

  // The attribute that identifies the copies (optional)
  fCopyIDAttribute = nullptr;
  if (!fCopyIDAttributeName.empty()) {
    auto *att = GateVAuxiliaryAttribute::GetAuxiliaryAttributeByName(
        fCopyIDAttributeName);
    fCopyIDAttribute = dynamic_cast<GateSplitCopyIDAttribute *>(att);
    if (fCopyIDAttribute == nullptr)
      Fatal("VolumeEntrySplittingActor '" + fActorName + "': '" +
            fCopyIDAttributeName + "' is not an active SplitCopyIDAttribute");
  }
}

void GateVolumeEntrySplittingActor::SteppingAction(G4Step *step) {
  if (fSplittingFactor <= 1)
    return;

  // Does the step end on the boundary of a split volume ...
  auto *post = step->GetPostStepPoint();
  if (post->GetStepStatus() != fGeomBoundary)
    return;
  const auto *post_pv = post->GetPhysicalVolume();
  if (post_pv == nullptr ||
      fSplitVolumes.count(post_pv->GetLogicalVolume()) == 0)
    return;
  // ... coming from outside of them ?
  const auto *pre_pv = step->GetPreStepPoint()->GetPhysicalVolume();
  if (pre_pv != nullptr && fSplitVolumes.count(pre_pv->GetLogicalVolume()) > 0)
    return;

  auto *track = step->GetTrack();
  if (track->GetTrackStatus() != fAlive)
    return;
  if (!fParticles.empty() && fParticles.count(track->GetDefinition()) == 0)
    return;
  const double energy = post->GetKineticEnergy();
  if (energy < fMinEnergy || energy > fMaxEnergy)
    return;

  // The track keeps 1/n of the weight (the post-step point too: its weight
  // is given to the pre-step point of the next step)
  const double w = track->GetWeight() / fSplittingFactor;
  track->SetWeight(w);
  post->SetWeight(w);

  // n - 1 copies at the same point, tracked as secondaries
  auto *secondaries = step->GetfSecondary();
  for (int i = 1; i < fSplittingFactor; i++) {
    auto *copy = new G4Track(*track);
    copy->SetWeight(w);
    copy->SetParentID(track->GetTrackID());
    copy->SetCreatorProcess(track->GetCreatorProcess());
    copy->SetTouchableHandle(post->GetTouchableHandle());
    copy->SetNextTouchableHandle(post->GetTouchableHandle());
    if (fCopyIDAttribute != nullptr)
      fCopyIDAttribute->MarkNewCopy(copy);
    secondaries->push_back(copy);
  }
  ++fNumberOfSplitParticles;
}
