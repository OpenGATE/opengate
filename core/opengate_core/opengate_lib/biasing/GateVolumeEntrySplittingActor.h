/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateVolumeEntrySplittingActor_h
#define GateVolumeEntrySplittingActor_h

#include "../GateVActor.h"
#include <G4ParticleDefinition.hh>
#include <atomic>
#include <pybind11/stl.h>
#include <unordered_set>

namespace py = pybind11;

class GateSplitCopyIDAttribute;

/*
 * Geometrical splitting at the entry of a set of volumes.
 *
 * The actor is attached to a volume that contains the split volumes (their
 * mother, or the world). When a step ends on the boundary of one of the split
 * volumes (or of its daughters), coming from outside of them, the particle
 * (if it is of a selected type, within the energy range) is split into n
 * copies: the track itself, with its weight divided by n, and n - 1 new
 * tracks at the same point (same direction, energy, polarization, time),
 * with the same weight, added as secondaries of the step. A particle that
 * leaves the split volumes and enters them again is split again.
 *
 * The split happens at the end of a step outside the split volumes, so the
 * weight is changed before any step in them: all the hits in the split
 * volumes have the new weight.
 *
 * Copies of one particle in one sensitive volume must not be added together
 * by the digitizer: use a SplitCopyIDAttribute (option copy_id_attribute)
 * and the adder option group_by_attribute.
 */

class GateVolumeEntrySplittingActor : public GateVActor {
public:
  explicit GateVolumeEntrySplittingActor(py::dict &user_info);

  void InitializeUserInfo(py::dict &user_info) override;
  void StartSimulationAction() override;
  void SteppingAction(G4Step *step) override;

  long GetNumberOfSplitParticles() const { return fNumberOfSplitParticles; }

protected:
  std::vector<std::string> fSplitVolumeNames;
  std::vector<std::string> fParticleNames;
  std::string fCopyIDAttributeName;
  int fSplittingFactor{1};
  double fMinEnergy{0};
  double fMaxEnergy{0};

  // set at the start of the simulation (read-only during the run)
  std::unordered_set<const G4LogicalVolume *> fSplitVolumes;
  std::unordered_set<const G4ParticleDefinition *> fParticles;
  GateSplitCopyIDAttribute *fCopyIDAttribute{nullptr};

  std::atomic<long> fNumberOfSplitParticles{0};
};

#endif // GateVolumeEntrySplittingActor_h
