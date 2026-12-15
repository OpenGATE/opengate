/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateDigitizerAdderActor.h"
#include "../GateHelpers.h"
#include "../GateHelpersDict.h"
#include "GateDigiAdderInVolume.h"
#include "GateTDigiAttribute.h"
#include <sstream>

GateDigitizerAdderActor::threadLocalT::~threadLocalT() = default;

GateDigitizerAdderActor::GateDigitizerAdderActor(py::dict &user_info)
    : GateVDigitizerWithOutputActor(user_info, true) {
  // actions (in addition to the ones in GateVDigitizerWithOutputActor)
  fActions.insert("EndOfEventAction");
  fGroupVolume.SetDepth(-1);
  fPolicy = AdderPolicy::EnergyWinnerPosition;
  fTimeDifferenceFlag = false;
  fNumberOfHitsFlag = false;
  fWeightsAreUsedFlag = false;
}

GateDigitizerAdderActor::~GateDigitizerAdderActor() = default;

void GateDigitizerAdderActor::InitializeUserInfo(py::dict &user_info) {
  GateVDigitizerWithOutputActor::InitializeUserInfo(user_info);
  // policy
  fPolicy = AdderPolicy::Error;
  const auto policy = DictGetStr(user_info, "policy");
  if (policy == "EnergyWinnerPosition")
    fPolicy = AdderPolicy::EnergyWinnerPosition;
  else if (policy == "EnergyWeightedCentroidPosition")
    fPolicy = AdderPolicy::EnergyWeightedCentroidPosition;
  if (fPolicy == AdderPolicy::Error) {
    std::ostringstream oss;
    oss << "Error in GateDigitizerAdderActor: unknown policy. Must be "
           "EnergyWinnerPosition or EnergyWeightedCentroidPosition"
        << " while '" << policy << "' is read.";
    Fatal(oss.str());
  }

  // option
  fTimeDifferenceFlag = DictGetBool(user_info, "time_difference");
  fNumberOfHitsFlag = DictGetBool(user_info, "number_of_hits");
  fGroupByAttributeName = DictGetStr(user_info, "group_by_attribute");

  // optional policies for some attributes: {attribute name: policy}
  fAttributePolicies.InitializeUserInfo(user_info, "GateDigitizerAdderActor");

  // init
  fGroupVolume.SetDepth(-1);
}

void GateDigitizerAdderActor::SetGroupVolumeDepth(const int depth) {
  fGroupVolume.SetDepth(depth);
}

void GateDigitizerAdderActor::SetGroupVolumes(
    const std::vector<std::string> &names) {
  fGroupVolume.SetVolumes(names);
}

void GateDigitizerAdderActor::StartSimulationAction() {
  // Init output (do not initialize root because we may add some options)
  fInitializeRootTupleForMasterFlag = false;
  GateVDigitizerWithOutputActor::StartSimulationAction();
  fInitializeRootTupleForMasterFlag = true;
  fGroupVolume.Initialize(fActorName, "group_volume");

  // add the optional attributes if needed
  if (fTimeDifferenceFlag) {
    auto *att = new GateTDigiAttribute<double>("TimeDifference");
    fOutputDigiCollection->InitDigiAttribute(att);
  }
  if (fNumberOfHitsFlag) {
    auto *att = new GateTDigiAttribute<double>("NumberOfHits");
    fOutputDigiCollection->InitDigiAttribute(att);
  }
  fOutputDigiCollection->RootInitializeTupleForMaster();
  AddOutputTreeInfo(fOutputNameRoot, fOutputDigiCollection);

  // check required attributes
  CheckRequiredAttribute(fInputDigiCollection, "TotalEnergyDeposit");
  CheckRequiredAttribute(fInputDigiCollection, "PostPosition");
  CheckRequiredAttribute(fInputDigiCollection, "PreStepUniqueVolumeID");
  CheckRequiredAttribute(fInputDigiCollection, "GlobalTime");
  if (!fGroupByAttributeName.empty()) {
    CheckRequiredAttribute(fInputDigiCollection, fGroupByAttributeName);
    const auto type =
        fInputDigiCollection->GetDigiAttribute(fGroupByAttributeName)
            ->GetDigiAttributeType();
    if (type != 'I') {
      std::ostringstream oss;
      oss << "Error in GateDigitizerAdderActor '" << fActorName
          << "': group_by_attribute '" << fGroupByAttributeName
          << "' must be an int attribute.";
      Fatal(oss.str());
    }
  }

  // attributes with a policy
  fAttributePolicies.Check(
      fInputDigiCollection,
      {"TotalEnergyDeposit", "PostPosition", "GlobalTime"});
}

void GateDigitizerAdderActor::DigitInitialize(
    const std::vector<std::string> &attributes_not_in_filler) {
  // remove the attributes that will be computed here
  std::vector<std::string> att = attributes_not_in_filler;
  att.emplace_back("TotalEnergyDeposit");
  att.emplace_back("PostPosition");
  att.emplace_back("GlobalTime");
  if (fTimeDifferenceFlag)
    att.emplace_back("TimeDifference");
  if (fNumberOfHitsFlag)
    att.emplace_back("NumberOfHits");
  fAttributePolicies.AppendNames(att);
  GateVDigitizerWithOutputActor::DigitInitialize(att);

  // Get thread local variables
  auto &l = fThreadLocalData.Get();

  // set output pointers to the attributes needed for computation
  fOutputEdepAttribute =
      fOutputDigiCollection->GetDigiAttribute("TotalEnergyDeposit");
  fOutputPosAttribute = fOutputDigiCollection->GetDigiAttribute("PostPosition");
  fOutputGlobalTimeAttribute =
      fOutputDigiCollection->GetDigiAttribute("GlobalTime");
  if (fTimeDifferenceFlag)
    fOutputTimeDifferenceAttribute =
        fOutputDigiCollection->GetDigiAttribute("TimeDifference");
  if (fNumberOfHitsFlag)
    fOutputNumberOfHitsAttribute =
        fOutputDigiCollection->GetDigiAttribute("NumberOfHits");

  fAttributePolicies.SetCollections(fInputDigiCollection,
                                    fOutputDigiCollection);

  // set input pointers to the attributes needed for computation
  auto &lr = fThreadLocalVDigitizerData.Get();
  lr.fInputIter = fInputDigiCollection->NewIterator();
  lr.fInputIter.TrackAttribute("TotalEnergyDeposit", &l.edep);
  lr.fInputIter.TrackAttribute("PostPosition", &l.pos);
  lr.fInputIter.TrackAttribute("PreStepUniqueVolumeID", &l.volID);
  lr.fInputIter.TrackAttribute("GlobalTime", &l.time);

  // Weights?
  // If yes, we consider grouping for tracks with the exact same weights
  if (fInputDigiCollection->IsDigiAttributeExists("Weight")) {
    lr.fInputIter.TrackAttribute("Weight", &l.weight);
    fWeightsAreUsedFlag = true;
  }
  if (!fGroupByAttributeName.empty())
    lr.fInputIter.TrackAttribute(fGroupByAttributeName, &l.group);
}

void GateDigitizerAdderActor::EndOfEventAction(const G4Event *event) {
  // loop on all hits to group per volume ID
  auto &lr = fThreadLocalVDigitizerData.Get();
  auto &iter = lr.fInputIter;
  // no digi in this event: nothing to do
  if (!iter.GoToBegin())
    return;

  while (!iter.IsAtEnd()) {
    AddDigiPerVolume();
    iter++;
  }

  // create the output hits collection for grouped hits
  auto &l = fThreadLocalData.Get();

  for (auto &h : l.fMapOfDigiInVolume) {
    const auto &hit = h.second;
    // terminate the merge
    hit->Terminate();
    // Don't store anything if edep is zero
    if (hit->fFinalEdep > 0) {
      fOutputEdepAttribute->FillDValue(hit->fFinalEdep);
      fOutputPosAttribute->Fill3Value(hit->fFinalPosition);
      fOutputGlobalTimeAttribute->FillDValue(hit->fFinalTime);
      if (fTimeDifferenceFlag)
        fOutputTimeDifferenceAttribute->FillDValue(hit->fDifferenceTime);
      if (fNumberOfHitsFlag)
        fOutputNumberOfHitsAttribute->FillDValue(hit->fNumberOfHits);
      fAttributePolicies.Fill(hit->fAttributeTracker);
      lr.fDigiAttributeFiller->Fill(hit->fFinalIndex);
    }
  }

  // reset the structure of hits
  l.fMapOfDigiInVolume.clear();
}

GateDigiAdderInVolume *GateDigitizerAdderActor::AddDigiPerVolume() const {
  auto &l = fThreadLocalData.Get();
  auto &lr = fThreadLocalVDigitizerData.Get();
  const auto &i = lr.fInputIter.fIndex;

  if (*l.edep == 0)
    return nullptr;

  // Create an efficient key for grouping hits.
  // This key combines the volume ID and, if needed, the track weight.
  DigiKey key{};

  // 1. Get the cached hash of the volume ID string based on the required depth
  // (fixed, or the depth of the group volume of this hit when a list is given).
  // This function handles caching internally
  const auto *vid = l.volID->get();
  key.volumeID =
      vid->GetIdUpToDepthAsHash(fGroupVolume.GetDepthOrFatal(&vid->fTouchable));

  // 2. Get the weight. If VRT is used, we must group only hits with the
  // exact same weight. To do this safely with floating-point numbers,
  // we use their underlying bit representation as part of the key.
  key.weightBits = 0; // Default value if weights are not used
  if (fWeightsAreUsedFlag) {
    // this copies the bit pattern of the double into the uint64_t.
    std::memcpy(&key.weightBits, l.weight, sizeof(double));
  }

  // 3. Optional group (e.g. the copies of a splitting)
  key.group = 0;
  if (!fGroupByAttributeName.empty())
    key.group = *l.group;

  // Find or create an entry in the map for this unique key.
  if (l.fMapOfDigiInVolume.find(key) == l.fMapOfDigiInVolume.end()) {
    // If no entry exists, create a new one.
    l.fMapOfDigiInVolume[key] = std::make_unique<GateDigiAdderInVolume>(
        fPolicy, fTimeDifferenceFlag, fNumberOfHitsFlag);
  }

  // Update the adder (either newly created or pre-existing).
  auto &adder = l.fMapOfDigiInVolume[key];
  adder->Update(i, *l.edep, *l.pos, *l.time);

  // Attributes with a policy (energy winner: the deposited energy)
  fAttributePolicies.Update(adder->fAttributeTracker, i, *l.time, *l.edep);
  return adder.get();
}
