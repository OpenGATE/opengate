/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateVolumeDepthSelector_h
#define GateVolumeDepthSelector_h

#include <string>
#include <vector>

class G4LogicalVolume;
class G4NavigationHistory;

/*
 * Select, for a hit, the depth in the volume tree of the volume used to
 * group hits (option group_volume) or to discretize the position (option
 * discretize_volume). Two modes:
 *  - one fixed depth (one volume name in Python): -1 means the hit volume
 *    itself. No check, so no cost.
 *  - a list of volumes (one or several names): the depth of the deepest
 *    volume, among the hit volume and its mothers, that is one of the list.
 *    The volumes can be at different depths. kNotFound if none.
 */

class GateVolumeDepthSelector {
public:
  static constexpr int kNotFound = -2;

  void SetDepth(int depth);

  void SetVolumes(const std::vector<std::string> &names);

  // Find the logical volumes (list mode). Must be called once the geometry
  // is built; fatal error if a volume does not exist.
  void Initialize(const std::string &actor_name,
                  const std::string &option_name);

  bool IsList() const { return fIsList; }

  int GetDepth(const G4NavigationHistory *history) const {
    if (!fIsList)
      return fDepth;
    return FindDepth(history);
  }

  // As GetDepth, with a fatal error (path of the hit volume) if the hit is
  // not inside one of the volumes
  int GetDepthOrFatal(const G4NavigationHistory *history) const;

  std::string GetVolumeNames() const;

protected:
  int FindDepth(const G4NavigationHistory *history) const;

  bool fIsList = false;
  int fDepth = -1;
  std::vector<std::string> fNames;
  std::vector<G4LogicalVolume *> fLogicalVolumes;
  std::string fActorName;
  std::string fOptionName;
};

#endif // GateVolumeDepthSelector_h
