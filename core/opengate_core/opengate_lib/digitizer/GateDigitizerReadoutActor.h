/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateDigitizerDiscretizerActor_h
#define GateDigitizerDiscretizerActor_h

#include "GateDigitizerAdderActor.h"
#include <G4Cache.hh>
#include <G4Navigator.hh>
#include <pybind11/stl.h>

namespace py = pybind11;

/*
 * Create a collection of "Singles". Perform a GateDigitizerAdderActor +
 * discretization of the final position.
 *
 * The final position is the centre of the discretize volume that contains
 * it. Every hit must be inside the discretize volume (same logical volume
 * at the same depth in the tree), or the simulation stops. When the final
 * position is not inside the discretize volume (e.g. a centroid in the gap
 * between two crystals), the single goes to the centre of the nearest
 * discretize volume among those of its hits, and is counted.
 */

class GateDigiAdderInVolume;
class G4LogicalVolume;
class G4NavigationHistory;

class GateDigitizerReadoutActor : public GateDigitizerAdderActor {

public:
  explicit GateDigitizerReadoutActor(py::dict &user_info);

  ~GateDigitizerReadoutActor() override;

  // Called when the simulation start (master thread only)
  void StartSimulationAction() override;

  // Called every time a Run starts (all threads)
  void BeginOfRunAction(const G4Run *run) override;

  // Called every time an Event ends
  void EndOfEventAction(const G4Event *event) override;

  // Called by every worker when the simulation is about to end
  // (after last run)
  void EndOfSimulationWorkerAction(const G4Run * /*lastRun*/) override;

  void SetDiscretizeVolume(const std::string &name, int depth);

  // Number of singles whose final position was outside the discretize volume
  unsigned long GetNumberOfSnappedSingles() const {
    return fNumberOfSnappedSingles;
  }

protected:
  bool IsDiscretizeVolume(const G4NavigationHistory *history) const;

  void
  FatalHitOutsideDiscretizeVolume(const G4NavigationHistory *history) const;

  std::string fDiscretizeVolumeName;
  int fDiscretizeVolumeDepth;
  G4LogicalVolume *fDiscretizeLogicalVolume;
  unsigned long fNumberOfSnappedSingles; // global instance

  struct threadLocalReadoutT {
    G4Navigator *fNavigator = nullptr;
    unsigned long fNumberOfSnappedSingles = 0; // thread local instance
  };
  G4Cache<threadLocalReadoutT> fThreadLocalReadoutData;
};

#endif // GateDigitizerDiscretizerActor_h
