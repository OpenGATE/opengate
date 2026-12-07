/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeExitCloningActor.h"
#include "../GateHelpersDict.h"
#include "../GateSplitCopyIDAttribute.h"
#include <G4ParticleTable.hh>
#include <G4RunManager.hh>

GateVolumeExitCloningActor::GateVolumeExitCloningActor(py::dict &user_info)
    : GateVActor(user_info, true) {}

void GateVolumeExitCloningActor::InitializeUserInfo(py::dict &user_info) {
  GateVActor::InitializeUserInfo(user_info);
  const std::string name = "VolumeExitCloningActor '" + fActorName + "'";
  fParticleNames = DictGetVecStr(user_info, "particles");
  fCopyIDAttributeName = DictGetStr(user_info, "copy_id_attribute");
  fMinEnergy = DictGetDouble(user_info, "min_energy");
  fMaxEnergy = DictGetDouble(user_info, "max_energy");
  fKeepOriginal = DictGetBool(user_info, "keep_original");

  // The transforms (prepared by the Python side: one entry per clone)
  fTranslations = DictGetVecG4ThreeVector(user_info, "translations");
  const auto n = fTranslations.size();
  if (n == 0)
    Fatal(name + ": no clone (translations is empty)");
  const auto rotations = DictGetVecofVecDouble(user_info, "rotations_flat");
  const auto weights = DictGetVecDouble(user_info, "weights");
  if (rotations.size() != n || weights.size() != n)
    Fatal(name + ": translations, rotations and weights must have the same "
                 "length");
  fRotations.resize(n);
  fHasRotation.resize(n);
  fWeights = weights;
  for (size_t k = 0; k < n; k++) {
    const auto &r = rotations[k];
    if (r.size() != 9)
      Fatal(name + ": a rotation must be a 3x3 matrix");
    const G4ThreeVector c1(r[0], r[3], r[6]);
    const G4ThreeVector c2(r[1], r[4], r[7]);
    const G4ThreeVector c3(r[2], r[5], r[8]);
    fRotations[k] = G4RotationMatrix(c1, c2, c3);
    fHasRotation[k] = !fRotations[k].isIdentity();
  }

  // The subsets (empty: one subset with all the clones)
  fSubsets.clear();
  for (const auto &s : DictGetVecofVecDouble(user_info, "subsets")) {
    std::vector<size_t> subset;
    for (const auto k : s) {
      if (k < 0 || static_cast<size_t>(k) >= n)
        Fatal(name + ": a subset contains a clone index out of range");
      subset.push_back(static_cast<size_t>(k));
    }
    fSubsets.push_back(subset);
  }
  if (fSubsets.empty()) {
    std::vector<size_t> all(n);
    for (size_t k = 0; k < n; k++)
      all[k] = k;
    fSubsets.push_back(all);
  }
}

void GateVolumeExitCloningActor::StartSimulationAction() {
  fNumberOfClonedParticles = 0;
  fNumberOfClones = 0;

  // The particles to clone (empty: all)
  fParticles.clear();
  for (const auto &name : fParticleNames) {
    if (name == "all") {
      fParticles.clear();
      break;
    }
    const auto *p = G4ParticleTable::GetParticleTable()->FindParticle(name);
    if (p == nullptr)
      Fatal("VolumeExitCloningActor '" + fActorName + "': unknown particle '" +
            name + "'");
    fParticles.insert(p);
  }

  // The attribute that identifies the clones (optional)
  fCopyIDAttribute = nullptr;
  if (!fCopyIDAttributeName.empty()) {
    auto *att = GateVAuxiliaryAttribute::GetAuxiliaryAttributeByName(
        fCopyIDAttributeName);
    fCopyIDAttribute = dynamic_cast<GateSplitCopyIDAttribute *>(att);
    if (fCopyIDAttribute == nullptr)
      Fatal("VolumeExitCloningActor '" + fActorName + "': '" +
            fCopyIDAttributeName + "' is not an active SplitCopyIDAttribute");
  }
}

void GateVolumeExitCloningActor::SteppingAction(G4Step *step) {
  // Does the step leave the attached volume (into another volume, not out of
  // the world) ?
  auto *post = step->GetPostStepPoint();
  if (post->GetStepStatus() != fGeomBoundary)
    return;
  if (!IsStepExitingAttachedVolume(step))
    return;

  auto *track = step->GetTrack();
  if (track->GetTrackStatus() != fAlive)
    return;
  if (!fParticles.empty() && fParticles.count(track->GetDefinition()) == 0)
    return;
  const double energy = post->GetKineticEnergy();
  if (energy < fMinEnergy || energy > fMaxEnergy)
    return;
  // A clone (or a copy) is not cloned again
  if (fCopyIDAttribute != nullptr && fCopyIDAttribute->GetCopyID(track) != 0)
    return;

  // The subset of this event
  const auto event_id =
      G4RunManager::GetRunManager()->GetCurrentEvent()->GetEventID();
  const auto &subset = fSubsets[event_id % fSubsets.size()];

  const auto &position = post->GetPosition();
  const auto &direction = post->GetMomentumDirection();
  const auto &polarization = post->GetPolarization();
  const double w = track->GetWeight();
  auto *secondaries = step->GetfSecondary();
  for (const auto k : subset) {
    // no touchable copied: the clone is located by the navigator when it
    // starts (an empty touchable handle cannot be assigned)
    auto *clone = new G4Track(*track, false);
    if (fHasRotation[k]) {
      clone->SetPosition(fRotations[k] * position + fTranslations[k]);
      clone->SetMomentumDirection(fRotations[k] * direction);
      clone->SetPolarization(fRotations[k] * polarization);
    } else {
      clone->SetPosition(position + fTranslations[k]);
      clone->SetMomentumDirection(direction);
      clone->SetPolarization(polarization);
    }
    clone->SetKineticEnergy(energy);
    clone->SetGlobalTime(post->GetGlobalTime());
    clone->SetLocalTime(post->GetLocalTime());
    clone->SetProperTime(post->GetProperTime());
    clone->SetWeight(w * fWeights[k]);
    clone->SetParentID(track->GetTrackID());
    clone->SetCreatorProcess(track->GetCreatorProcess());
    if (fCopyIDAttribute != nullptr)
      fCopyIDAttribute->MarkNewCopy(clone);
    secondaries->push_back(clone);
  }
  fNumberOfClones += static_cast<long>(subset.size());
  ++fNumberOfClonedParticles;

  if (!fKeepOriginal)
    track->SetTrackStatus(fStopAndKill);
}
