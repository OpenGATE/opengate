/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateDigitizerReadoutActor.h"
#include "../GateHelpers.h"
#include "GateDigiAdderInVolume.h"
#include <G4LogicalVolumeStore.hh>
#include <G4NavigationHistory.hh>
#include <G4Navigator.hh>
#include <G4PhysicalVolumeStore.hh>
#include <algorithm>
#include <limits>
#include <sstream>

G4Mutex SetSnappedSinglesMutex = G4MUTEX_INITIALIZER;

GateDigitizerReadoutActor::GateDigitizerReadoutActor(py::dict &user_info)
    : GateDigitizerAdderActor(user_info) {
  fDiscretizeVolumeDepth = -1;
  fDiscretizeLogicalVolume = nullptr;
  fNumberOfSnappedSingles = 0;
}

GateDigitizerReadoutActor::~GateDigitizerReadoutActor() = default;

void GateDigitizerReadoutActor::SetDiscretizeVolume(const std::string &name,
                                                    const int depth) {
  fDiscretizeVolumeName = name;
  fDiscretizeVolumeDepth = depth;
}

void GateDigitizerReadoutActor::StartSimulationAction() {
  GateDigitizerAdderActor::StartSimulationAction();
  fNumberOfSnappedSingles = 0;
  // check param
  if (fDiscretizeVolumeDepth <= 0) {
    Fatal("Error in GateDigitizerReadoutActor '" + fActorName +
          "', the depth of the discretize volume must be positive");
  }
  fDiscretizeLogicalVolume = G4LogicalVolumeStore::GetInstance()->GetVolume(
      fDiscretizeVolumeName, false);
  if (fDiscretizeLogicalVolume == nullptr) {
    Fatal("Error in GateDigitizerReadoutActor '" + fActorName +
          "', cannot find the discretize volume '" + fDiscretizeVolumeName +
          "'");
  }
}

bool GateDigitizerReadoutActor::IsDiscretizeVolume(
    const G4NavigationHistory *history) const {
  // true if the volume at the depth of the discretize volume is the
  // discretize volume (one of its copies)
  return static_cast<int>(history->GetDepth()) >= fDiscretizeVolumeDepth &&
         history->GetVolume(fDiscretizeVolumeDepth)->GetLogicalVolume() ==
             fDiscretizeLogicalVolume;
}

void GateDigitizerReadoutActor::FatalHitOutsideDiscretizeVolume(
    const G4NavigationHistory *history) const {
  std::ostringstream oss;
  oss << "Error in GateDigitizerReadoutActor '" << fActorName
      << "': a hit is in the volume ";
  for (size_t i = 0; i <= history->GetDepth(); i++) {
    oss << (i == 0 ? "" : " > ") << history->GetVolume(i)->GetName();
  }
  oss << ", which is not inside the discretize volume '"
      << fDiscretizeVolumeName << "' (depth " << fDiscretizeVolumeDepth
      << " in the volume tree). All the volumes of a readout must be inside "
         "the discretize volume; use one readout per group of volumes.";
  Fatal(oss.str());
}

void GateDigitizerReadoutActor::BeginOfRunAction(const G4Run *run) {
  GateDigitizerAdderActor::BeginOfRunAction(run);
  if (run->GetRunID() == 0) {
    // Init a navigator that will be used to find the transform
    auto pvs = G4PhysicalVolumeStore::GetInstance();
    auto world = pvs->GetVolume("world");
    auto &lr = fThreadLocalReadoutData.Get();
    lr.fNavigator = new G4Navigator();
    lr.fNavigator->SetWorldVolume(world);
    lr.fNumberOfSnappedSingles = 0;
  } else {
    auto &lr = fThreadLocalReadoutData.Get();
    lr.fNavigator->ResetStackAndState();
  }
}

void GateDigitizerReadoutActor::EndOfEventAction(const G4Event * /*unused*/) {
  auto &lr = fThreadLocalVDigitizerData.Get();
  // loop on all digi to group per volume ID
  auto &iter = lr.fInputIter;
  // no digi in this event: nothing to do
  if (!iter.GoToBegin())
    return;
  auto &l = fThreadLocalData.Get();
  auto &lro = fThreadLocalReadoutData.Get();
  while (!iter.IsAtEnd()) {
    auto *adder = AddDigiPerVolume();
    if (adder != nullptr) {
      // the hit must be inside the discretize volume
      const auto *history = &l.volID->get()->fTouchable;
      if (!IsDiscretizeVolume(history))
        FatalHitOutsideDiscretizeVolume(history);
      // keep the centre of its discretize volume (candidate for the single)
      const auto c = history->GetTransform(fDiscretizeVolumeDepth)
                         .InverseTransformPoint(G4ThreeVector());
      auto &centres = adder->fDiscretizeCentres;
      if (std::find(centres.begin(), centres.end(), c) == centres.end())
        centres.push_back(c);
    }
    iter++;
  }

  // create the output digi collection for grouped digi
  for (auto &h : l.fMapOfDigiInVolume) {
    const auto &digi = h.second;
    // terminate the merge
    digi->Terminate();

    // Only store if edep is not zero
    if (digi->fFinalEdep > 0) {
      // Discretize: find the volume that contains the position
      G4TouchableHistory touchable;
      lro.fNavigator->LocateGlobalPointAndUpdateTouchable(digi->fFinalPosition,
                                                          &touchable);
      G4ThreeVector c;
      const auto *history = touchable.GetHistory();
      if (IsDiscretizeVolume(history)) {
        // centre of the volume (0,0,0) in the world coordinate system
        c = history->GetTransform(fDiscretizeVolumeDepth)
                .InverseTransformPoint(c);
      } else {
        // The final position is outside the discretize volume (e.g. a
        // centroid in the gap between two crystals): nearest discretize
        // volume among those of the hits
        auto dmin = std::numeric_limits<double>::max();
        for (const auto &cc : digi->fDiscretizeCentres) {
          const auto d = (cc - digi->fFinalPosition).mag2();
          if (d < dmin) {
            dmin = d;
            c = cc;
          }
        }
        lro.fNumberOfSnappedSingles++;
      }
      digi->fFinalPosition.set(c.getX(), c.getY(), c.getZ());

      // (all "Fill" calls are thread local)
      fOutputEdepAttribute->FillDValue(digi->fFinalEdep);
      fOutputPosAttribute->Fill3Value(digi->fFinalPosition);
      fOutputGlobalTimeAttribute->FillDValue(digi->fFinalTime);
      if (fTimeDifferenceFlag)
        fOutputTimeDifferenceAttribute->FillDValue(digi->fDifferenceTime);
      if (fNumberOfHitsFlag)
        fOutputNumberOfHitsAttribute->FillDValue(digi->fNumberOfHits);
      fAttributePolicies.Fill(digi->fAttributeTracker);
      lr.fDigiAttributeFiller->Fill(digi->fFinalIndex);
    }
  }

  // reset the structure of digi
  l.fMapOfDigiInVolume.clear();
}

void GateDigitizerReadoutActor::EndOfSimulationWorkerAction(
    const G4Run *lastRun) {
  auto &lr = fThreadLocalReadoutData.Get();
  {
    G4AutoLock mutex(&SetSnappedSinglesMutex);
    fNumberOfSnappedSingles += lr.fNumberOfSnappedSingles;
  }
  GateVDigitizerWithOutputActor::EndOfSimulationWorkerAction(lastRun);
}
