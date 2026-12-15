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
#include <algorithm>
#include <cfloat>
#include <cmath>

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
  const auto clone_at = DictGetStr(user_info, "clone_at");
  if (clone_at != "exit" && clone_at != "step_start")
    Fatal(name + ": clone_at must be 'exit' or 'step_start', not '" + clone_at +
          "'");
  fCloneAtStepStart = clone_at == "step_start";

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

  // The acceptance boxes (empty: no test): per clone, 15 values per box,
  // center (3), rotation (9, row-major, box -> world), half size (3)
  fAcceptanceBoxes.clear();
  const auto boxes = DictGetVecofVecDouble(user_info, "acceptance_boxes_flat");
  if (!boxes.empty()) {
    if (boxes.size() != n)
      Fatal(name + ": acceptance_boxes must have one list per clone");
    fAcceptanceBoxes.resize(n);
    for (size_t k = 0; k < n; k++) {
      const auto &v = boxes[k];
      if (v.size() % 15 != 0)
        Fatal(name + ": an acceptance box is 15 values");
      for (size_t i = 0; i < v.size(); i += 15) {
        AcceptanceBox b;
        b.center = G4ThreeVector(v[i], v[i + 1], v[i + 2]);
        const auto *r = &v[i + 3];
        const G4RotationMatrix rot(G4ThreeVector(r[0], r[3], r[6]),
                                   G4ThreeVector(r[1], r[4], r[7]),
                                   G4ThreeVector(r[2], r[5], r[8]));
        b.inverse_rotation = rot.inverse();
        b.half_size = G4ThreeVector(v[i + 12], v[i + 13], v[i + 14]);
        fAcceptanceBoxes[k].push_back(b);
      }
    }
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

bool GateVolumeExitCloningActor::LineMeetsBox(const G4ThreeVector &x,
                                              const G4ThreeVector &d,
                                              const AcceptanceBox &b) {
  // slab test in the frame of the box, for t >= 0
  const auto q = b.inverse_rotation * (x - b.center);
  const auto v = b.inverse_rotation * d;
  double tmin = 0;
  double tmax = DBL_MAX;
  for (int i = 0; i < 3; i++) {
    const double h = b.half_size[i];
    if (std::abs(v[i]) < 1e-300) {
      if (std::abs(q[i]) > h)
        return false;
      continue;
    }
    double t1 = (-h - q[i]) / v[i];
    double t2 = (h - q[i]) / v[i];
    if (t1 > t2)
      std::swap(t1, t2);
    tmin = std::max(tmin, t1);
    tmax = std::min(tmax, t2);
    if (tmax < tmin)
      return false;
  }
  return true;
}

void GateVolumeExitCloningActor::StartSimulationAction() {
  fNumberOfClonedParticles = 0;
  fNumberOfClones = 0;
  fNumberOfRejectedClones = 0;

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

  // The start point of the clones: the exit point, or the start of the step
  // (same direction, energy and polarization: no interaction on the step,
  // which ends on the boundary)
  const auto *start = fCloneAtStepStart ? step->GetPreStepPoint() : post;
  const auto &position = start->GetPosition();
  const auto &direction = post->GetMomentumDirection();
  const auto &polarization = post->GetPolarization();
  const double w = track->GetWeight();
  auto *secondaries = step->GetfSecondary();
  long created = 0;
  long rejected = 0;
  for (const auto k : subset) {
    const auto x = fHasRotation[k] ? fRotations[k] * position + fTranslations[k]
                                   : position + fTranslations[k];
    const auto d = fHasRotation[k] ? fRotations[k] * direction : direction;
    if (!fAcceptanceBoxes.empty() && !fAcceptanceBoxes[k].empty()) {
      bool hit = false;
      for (const auto &b : fAcceptanceBoxes[k]) {
        if (LineMeetsBox(x, d, b)) {
          hit = true;
          break;
        }
      }
      if (!hit) {
        ++rejected;
        continue;
      }
    }
    // no touchable copied: the clone is located by the navigator when it
    // starts (an empty touchable handle cannot be assigned)
    auto *clone = new G4Track(*track, false);
    clone->SetPosition(x);
    clone->SetMomentumDirection(d);
    clone->SetPolarization(fHasRotation[k] ? fRotations[k] * polarization
                                           : polarization);
    clone->SetKineticEnergy(energy);
    clone->SetGlobalTime(start->GetGlobalTime());
    clone->SetLocalTime(start->GetLocalTime());
    clone->SetProperTime(start->GetProperTime());
    clone->SetWeight(w * fWeights[k]);
    clone->SetParentID(track->GetTrackID());
    clone->SetCreatorProcess(track->GetCreatorProcess());
    if (fCopyIDAttribute != nullptr)
      fCopyIDAttribute->MarkNewCopy(clone);
    secondaries->push_back(clone);
    ++created;
  }
  fNumberOfClones += created;
  fNumberOfRejectedClones += rejected;
  ++fNumberOfClonedParticles;

  if (!fKeepOriginal)
    track->SetTrackStatus(fStopAndKill);
}
