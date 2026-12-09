/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeDepthSelector.h"
#include "../GateHelpers.h"
#include <G4LogicalVolumeStore.hh>
#include <G4NavigationHistory.hh>
#include <algorithm>
#include <sstream>

void GateVolumeDepthSelector::SetDepth(const int depth) {
  fIsList = false;
  fDepth = depth;
  fNames.clear();
  fLogicalVolumes.clear();
}

void GateVolumeDepthSelector::SetVolumes(
    const std::vector<std::string> &names) {
  fIsList = true;
  fDepth = -1;
  fNames = names;
  fLogicalVolumes.clear();
}

void GateVolumeDepthSelector::Initialize(const std::string &actor_name,
                                         const std::string &option_name) {
  fActorName = actor_name;
  fOptionName = option_name;
  fLogicalVolumes.clear();
  if (!fIsList)
    return;
  if (fNames.empty()) {
    Fatal("Error in the actor '" + fActorName + "': the list " + fOptionName +
          " is empty");
  }
  auto *store = G4LogicalVolumeStore::GetInstance();
  for (const auto &name : fNames) {
    auto *lv = store->GetVolume(name, false);
    if (lv == nullptr) {
      Fatal("Error in the actor '" + fActorName + "', option " + fOptionName +
            ": cannot find the volume '" + name + "'");
    }
    fLogicalVolumes.push_back(lv);
  }
}

int GateVolumeDepthSelector::FindDepth(
    const G4NavigationHistory *history) const {
  // from the hit volume up to the world: the first (deepest) volume of the
  // list. Usually a few volumes and a few pointer compares.
  for (int d = static_cast<int>(history->GetDepth()); d >= 0; d--) {
    const auto *lv = history->GetVolume(d)->GetLogicalVolume();
    if (std::find(fLogicalVolumes.begin(), fLogicalVolumes.end(), lv) !=
        fLogicalVolumes.end())
      return d;
  }
  return kNotFound;
}

int GateVolumeDepthSelector::GetDepthOrFatal(
    const G4NavigationHistory *history) const {
  const int d = GetDepth(history);
  if (d != kNotFound)
    return d;
  std::ostringstream oss;
  oss << "Error in the actor '" << fActorName << "': a hit is in the volume ";
  for (size_t i = 0; i <= history->GetDepth(); i++) {
    oss << (i == 0 ? "" : " > ") << history->GetVolume(i)->GetName();
  }
  oss << ", which is not inside any volume of " << fOptionName << " ("
      << GetVolumeNames() << ").";
  Fatal(oss.str());
  return kNotFound;
}

std::string GateVolumeDepthSelector::GetVolumeNames() const {
  std::ostringstream oss;
  for (size_t i = 0; i < fNames.size(); i++)
    oss << (i == 0 ? "'" : ", '") << fNames[i] << "'";
  return oss.str();
}
