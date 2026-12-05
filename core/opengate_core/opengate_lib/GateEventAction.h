/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateEventAction_h
#define GateEventAction_h

#include "GateVActor.h"
#include <G4Event.hh>
#include <G4UserEventAction.hh>

class GateEventAction : public G4UserEventAction {

public:
  GateEventAction();

  virtual ~GateEventAction() {}

  void RegisterActor(GateVActor *actor);

  virtual void BeginOfEventAction(const G4Event *event);

  virtual void EndOfEventAction(const G4Event *event);

  bool fChemistryIsActive;

protected:
  std::vector<GateVActor *> fBeginOfEventAction_actors;
  std::vector<GateVActor *> fEndOfEventAction_actors;

  // The actors with kSkipEventActionsWithoutHit are not called when the
  // event (End) or the previous event (Begin) had no hit. Disabled if one
  // actor has kNeverSkipEventActions.
  bool fSkipEnabled = true;
  // this thread's GateVActor::HitInEventFlag (set at the first event)
  bool *fHitInEventFlag = nullptr;
};

#endif // GateEventAction_h
