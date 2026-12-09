/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateDigitizerAdderActor_h
#define GateDigitizerAdderActor_h

#include "GateDigiAttributePolicies.h"
#include "GateVDigitizerWithOutputActor.h"
#include "GateVolumeDepthSelector.h"
#include <G4Cache.hh>
#include <cstdint> // Required for uint64_t
#include <memory>
#include <pybind11/stl.h>

namespace py = pybind11;

/*
 * Create a collection of "singles":
 *
 * - when every event ends, we consider all digi in the bottom most volume
 * - sum all deposited energy
 * - compute one single position, either the one the digi with the max energy
 * (EnergyWinnerPosition) or the energy weighted position
 * (EnergyWeightedCentroidPosition)
 *
 * Warning: if the volume is composed of several sub volumes, digi will be
 * grouped independently for all sub-volumes. This is determined thanks to the
 * UniqueVolumeID.
 *
 * Warning: digi will also be grouped according to their weights (for VRT
 * methods)
 *
 * Option group_by_attribute: digi are also grouped by the value of this int
 * attribute (e.g. the SplitCopyIDAttribute: the copies of a splitting are
 * processed as separate histories)
 *
 * Warning: digi are gathered per Event, not per time.
 *
 */

class GateDigiAdderInVolume;

class GateDigitizerAdderActor : public GateVDigitizerWithOutputActor {

public:
  enum AdderPolicy {
    Error,
    EnergyWinnerPosition,
    EnergyWeightedCentroidPosition
  };

  // constructor
  explicit GateDigitizerAdderActor(py::dict &user_info);

  // destructor
  ~GateDigitizerAdderActor() override;

  void InitializeUserInfo(py::dict &user_info) override;

  // Called when the simulation starts (master thread only)
  void StartSimulationAction() override;

  // Called every time an Event ends (all threads)
  void EndOfEventAction(const G4Event *event) override;

  void SetGroupVolumeDepth(int depth);

  void SetGroupVolumes(const std::vector<std::string> &names);

protected:
  // A compact key for grouping hits.
  // It combines the volume ID (as a hash of the depth-specific string)
  // and the weight (as its bit representation) for exact matching.
  struct DigiKey {
    uint64_t volumeID;
    uint64_t weightBits;
    int group;

    bool operator<(const DigiKey &other) const {
      if (volumeID != other.volumeID) {
        return volumeID < other.volumeID;
      }
      if (weightBits != other.weightBits) {
        return weightBits < other.weightBits;
      }
      return group < other.group;
    }
  };

  GateVolumeDepthSelector fGroupVolume;
  AdderPolicy fPolicy;
  bool fTimeDifferenceFlag;
  bool fNumberOfHitsFlag;
  bool fWeightsAreUsedFlag;
  std::string fGroupByAttributeName;

  GateVDigiAttribute *fOutputEdepAttribute{};
  GateVDigiAttribute *fOutputPosAttribute{};
  GateVDigiAttribute *fOutputGlobalTimeAttribute{};
  GateVDigiAttribute *fOutputTimeDifferenceAttribute{};
  GateVDigiAttribute *fOutputNumberOfHitsAttribute{};

  // attributes with a user-defined policy (see attribute_policies)
  GateDigiAttributePolicies fAttributePolicies;

  void DigitInitialize(
      const std::vector<std::string> &attributes_not_in_filler) override;

  // Add the current hit to the digi of its volume; returns that digi
  // (nullptr if the hit has no deposited energy)
  GateDigiAdderInVolume *AddDigiPerVolume() const;

  // During computation (thread local)
  struct threadLocalT {
    std::map<DigiKey, std::unique_ptr<GateDigiAdderInVolume>>
        fMapOfDigiInVolume;

    double *edep;
    G4ThreeVector *pos;
    GateUniqueVolumeID::Pointer *volID;
    double *time;
    double *weight;
    int *group;
    int64_t *track_info_id;

    ~threadLocalT();
  };
  G4Cache<threadLocalT> fThreadLocalData;
};

#endif // GateDigitizerAdderActor_h
