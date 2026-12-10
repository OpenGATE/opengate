
/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateTreatmentPlanPBSource_h
#define GateTreatmentPlanPBSource_h

#include "CLHEP/Random/RandGeneral.h"
#include "GateSingleParticleSourcePencilBeam.h"
#include "GateVSource.h"
#include "Randomize.hh"

#include <memory>
#include <vector>

#include <pybind11/stl.h>

namespace py = pybind11;

class GateTreatmentPlanPBSource : public GateVSource
{
public:
    GateTreatmentPlanPBSource();
    ~GateTreatmentPlanPBSource() override;

    void InitializeUserInfo(py::dict &user_info) override;

    void GeneratePrimaries(
        G4Event *event,
        double time) override;

    double PrepareNextTime(
        double current_simulation_time,
        double NumberOfGeneratedEvents) override;

    void PrepareNextRun() override;

    double CalcNextTime(double current_simulation_time) override;

    py::list GetGeneratedPrimaries();

protected:

    // Data private to each Geant4 worker thread
    struct threadLocalTPSource
    {
        std::unique_ptr<GateSingleParticleSourcePencilBeam> fSPS_PB;
        std::unique_ptr<CLHEP::HepJamesRandom> fSpotEngine;
        std::unique_ptr<CLHEP::RandGeneral> fDistriGeneral;
        std::vector<int> fNbIonsToGenerate;

        int fCurrentSpot = 0;
        int fPreviousSpot = -1;
        bool fInitialized = false;
    };

    G4Cache<threadLocalTPSource> fThreadLocalDataTPSource;

    threadLocalTPSource &GetThreadLocalDataTPSource();

    // Shared treatment-plan configuration (read-only during generation)
    bool fSortedSpotGenerationFlag = false;
    bool fIsIon = false;

    std::vector<double> fPDF;
    std::vector<double> fSpotWeight;
    std::vector<double> fSpotEnergy;
    std::vector<double> fSigmaEnergy;

    std::vector<std::vector<double>> fPhSpaceX;
    std::vector<std::vector<double>> fPhSpaceY;

    std::vector<G4ThreeVector> fSpotPosition;
    std::vector<G4RotationMatrix> fSpotRotation;

    int fTotalNumberOfSpots = 0;

    // Ion configuration
    int fA = 0;
    int fZ = 0;
    double fE = 0.0;

    // Particle definition for non-ion particles
    G4ParticleDefinition *fParticleDefinition = nullptr;

    // Initialization
    void InitializeParticle(py::dict &user_info);
    void InitializeIon(py::dict &user_info);

    void InitializeThread();
    void InitRandomEngine();

    // Spot generation
    void FindNextSpot(const G4Event *event);
    void ConfigureSingleSpot();

    // Pencil-beam source configuration
    void UpdateEnergySPS(double energy, double sigma);

    void UpdatePositionSPS(
        const G4ThreeVector &localTransl,
        const G4RotationMatrix &localRot);
};

#endif // GateTreatmentPlanPBSource_h
