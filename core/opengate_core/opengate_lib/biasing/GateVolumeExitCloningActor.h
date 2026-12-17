/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateVolumeExitCloningActor_h
#define GateVolumeExitCloningActor_h

#include "../GateVActor.h"
#include <G4ParticleDefinition.hh>
#include <G4RotationMatrix.hh>
#include <G4ThreeVector.hh>
#include <atomic>
#include <pybind11/stl.h>
#include <unordered_set>

namespace py = pybind11;

class GateSplitCopyIDAttribute;

/*
 * Clones of the particles that exit a volume, moved by rigid transforms.
 *
 * The actor is attached to a volume (e.g. a patient). When a particle (of a
 * selected type, within the energy range) leaves it, n clones are created as
 * secondaries of the step: clone k is the particle moved by the transform k,
 * position R_k x + t_k, direction and polarization R_k d, with the weight
 * w * w_k. The particle itself is killed (or kept, option keep_original).
 *
 * Each clone usually reaches its own copy of the detector, placed by the user
 * with the same transform: the same exiting particles are then used for
 * several detector positions (or several detector designs) in one event.
 *
 * Subsets: the clones can be split into M subsets; the particles of event i
 * are only cloned to the subset i mod M.
 *
 * With a SplitCopyIDAttribute (option copy_id_attribute), each clone gets its
 * own copy ID and a particle with a non-zero copy ID is never cloned: a clone
 * that comes back into the attached volume is not cloned again.
 *
 * Start point (option clone_at): "exit" (default), the clones start where
 * the particle leaves the volume; "step_start", they start at the start of
 * the step that leaves it (the last point of interaction or of volume change
 * inside the attached volume, same direction and energy): each clone then
 * flies this last segment again in its own region, and meets what its region
 * holds there (e.g. a detector part inside the hull of the attached volume).
 *
 * Acceptance (option acceptance_boxes): for each clone, a list of oriented
 * boxes (in the frame of the clone, after the transform). The clone is
 * created only if its straight line (from its position, along its direction)
 * meets one of its boxes: the clones that cannot reach a detector are not
 * tracked. A clone without boxes is always created.
 */

class GateVolumeExitCloningActor : public GateVActor {
public:
  explicit GateVolumeExitCloningActor(py::dict &user_info);

  void InitializeUserInfo(py::dict &user_info) override;
  void StartSimulationAction() override;
  void SteppingAction(G4Step *step) override;

  long GetNumberOfClonedParticles() const { return fNumberOfClonedParticles; }
  long GetNumberOfClones() const { return fNumberOfClones; }
  long GetNumberOfRejectedClones() const { return fNumberOfRejectedClones; }

  struct AcceptanceBox {
    G4ThreeVector center;
    G4RotationMatrix inverse_rotation; // world -> box frame
    G4ThreeVector half_size;
  };
  static bool LineMeetsBox(const G4ThreeVector &x, const G4ThreeVector &d,
                           const AcceptanceBox &b);

protected:
  std::vector<std::string> fParticleNames;
  std::string fCopyIDAttributeName;
  double fMinEnergy{0};
  double fMaxEnergy{0};
  bool fKeepOriginal{false};
  bool fCloneAtStepStart{false};

  // one per clone
  std::vector<G4ThreeVector> fTranslations;
  std::vector<G4RotationMatrix> fRotations;
  std::vector<bool> fHasRotation;
  std::vector<double> fWeights;
  // acceptance boxes of each clone (empty: no test)
  std::vector<std::vector<AcceptanceBox>> fAcceptanceBoxes;
  // clone indices of each subset
  std::vector<std::vector<size_t>> fSubsets;

  // set at the start of the simulation (read-only during the run)
  std::unordered_set<const G4ParticleDefinition *> fParticles;
  GateSplitCopyIDAttribute *fCopyIDAttribute{nullptr};

  std::atomic<long> fNumberOfClonedParticles{0};
  std::atomic<long> fNumberOfClones{0};
  std::atomic<long> fNumberOfRejectedClones{0};
};

#endif // GateVolumeExitCloningActor_h
