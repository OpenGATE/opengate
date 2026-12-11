/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateSplitCopyIDAttribute_h
#define GateSplitCopyIDAttribute_h

#include "GateVAuxiliaryAttribute.h"

/*
 * Identify the copies created by a splitting (e.g. the
 * VolumeEntrySplittingActor), so that the digitizer can process each copy as
 * a separate history (adder option group_by_attribute).
 *
 * The value is 0 for a track that does not descend from a copy. A copy
 * starts a new lineage: its value is its own TrackID, and all its
 * descendants get the same value. The original track keeps its value.
 *
 * A splitting actor marks a new copy with MarkNewCopy() when it creates it;
 * the value is resolved to the TrackID when the copy starts to be tracked
 * (the TrackID is not known before the track is stacked).
 */

class GateSplitCopyIDAttribute : public GateVAuxiliaryAttribute {
public:
  explicit GateSplitCopyIDAttribute(py::dict &user_info);

  void InitializeCpp() override;
  int GetIValue(const G4Step *step) const override;
  void PreUserTrackingAction(const G4Track *track) override;
  void SteppingAction(const G4Step *step) override;

  // To be called by a splitting actor on each new copy (not on the original)
  void MarkNewCopy(const G4Track *track) const;

  // Value of a track (0 if not a copy)
  int GetCopyID(const G4Track *track) const;
};

#endif // GateSplitCopyIDAttribute_h
