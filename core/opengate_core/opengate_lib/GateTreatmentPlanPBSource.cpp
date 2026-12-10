
#include "GateTreatmentPlanPBSource.h"

#include "G4IonTable.hh"
#include "G4ParticleTable.hh"
#include "G4RandomTools.hh"

#include "GateHelpersDict.h"
#include "GateHelpersGeometry.h"

#include <G4UnitsTable.hh>

#include <algorithm>
#include <cstddef>
#include <string>


GateTreatmentPlanPBSource::GateTreatmentPlanPBSource()
    : GateVSource()
{
    fParticleDefinition = nullptr;
}


GateTreatmentPlanPBSource::~GateTreatmentPlanPBSource() = default;


GateTreatmentPlanPBSource::threadLocalTPSource &
GateTreatmentPlanPBSource::GetThreadLocalDataTPSource()
{
    return fThreadLocalDataTPSource.Get();
}


// -----------------------------------------------------------------------------
// Initialization
// -----------------------------------------------------------------------------

void GateTreatmentPlanPBSource::InitializeUserInfo(py::dict &user_info)
{
    GateVSource::InitializeUserInfo(user_info);

    // Particle configuration
    InitializeParticle(user_info);

    // Common treatment-plan configuration
    fPDF = DictGetVecDouble(user_info, "pdf");

    fSortedSpotGenerationFlag =
        DictGetBool(user_info, "sorted_spot_generation");

    // Spot-specific information
    fSpotWeight = DictGetVecDouble(user_info, "weights");
    fSpotEnergy = DictGetVecDouble(user_info, "energies");
    fSigmaEnergy = DictGetVecDouble(user_info, "energy_sigmas");

    fPhSpaceX = DictGetVecofVecDouble(user_info, "partPhSp_xV");
    fPhSpaceY = DictGetVecofVecDouble(user_info, "partPhSp_yV");

    fSpotPosition = DictGetVecG4ThreeVector(user_info, "positions");
    fSpotRotation = DictGetVecG4RotationMatrix(user_info, "rotations");

    fTotalNumberOfSpots = static_cast<int>(fSpotWeight.size());

    // Basic consistency checks
    if (fTotalNumberOfSpots <= 0)
    {
        Fatal("Treatment plan contains no spots.");
    }

    if (static_cast<int>(fPDF.size()) != fTotalNumberOfSpots)
    {
        Fatal("PDF size does not match the number of treatment-plan spots.");
    }

    if (fSpotEnergy.size() != fSpotWeight.size() ||
        fSigmaEnergy.size() != fSpotWeight.size() ||
        fSpotPosition.size() != fSpotWeight.size() ||
        fSpotRotation.size() != fSpotWeight.size() ||
        fPhSpaceX.size() != fSpotWeight.size() ||
        fPhSpaceY.size() != fSpotWeight.size())
    {
        Fatal("Inconsistent treatment-plan spot data sizes.");
    }

}


// Initialize the worker-specific objects.
// This function is called from GeneratePrimaries(), but performs
// actual initialization only once per worker.

void GateTreatmentPlanPBSource::InitializeThread()
{
    auto &ll = GetThreadLocalDataTPSource();

    if (ll.fInitialized)
        return;

    // Create the worker-specific pencil-beam source
    ll.fSPS_PB =
        std::make_unique<GateSingleParticleSourcePencilBeam>(
            std::string(),
            fAttachedToVolumeName);

    // Initialize the particle definition for this worker
    if (fIsIon)
    {
        auto *ionTable = G4IonTable::GetIonTable();

        auto *ion = ionTable->GetIon(fZ, fA, fE);

        if (ion == nullptr)
        {
            Fatal("Could not initialize the requested ion.");
        }

        ll.fSPS_PB->SetParticleDefinition(ion);
    }
    else
    {
        ll.fSPS_PB->SetParticleDefinition(fParticleDefinition);
    }

    InitRandomEngine();
    
    if(fSortedSpotGenerationFlag)
    {
        ll.fNbIonsToGenerate.assign(fTotalNumberOfSpots, 0);

        for (long int i = 0; i < fMaxN; i++)
        {
            int bin = fTotalNumberOfSpots * ll.fDistriGeneral->fire();
            bin = std::min(bin, fTotalNumberOfSpots - 1);

            ++ll.fNbIonsToGenerate[bin];
        }
    }

    ll.fInitialized = true;
}


// Initialize the random distribution using Geant4's worker-specific engine.

void GateTreatmentPlanPBSource::InitRandomEngine()
{
    auto &ll = GetThreadLocalDataTPSource();
    ll.fSpotEngine = std::make_unique<CLHEP::HepJamesRandom>();

    ll.fDistriGeneral =
        std::make_unique<CLHEP::RandGeneral>(
            *ll.fSpotEngine,                 // Pass by reference!
            fPDF.data(),
            fTotalNumberOfSpots,
            0);

}



// -----------------------------------------------------------------------------
// Time management
// -----------------------------------------------------------------------------

double GateTreatmentPlanPBSource::CalcNextTime(
    double current_simulation_time)
{
    double fakeActivity =
        static_cast<double>(fMaxN) * CLHEP::Bq;

    double timeDelta = 1.0 / fakeActivity;

    return current_simulation_time + timeDelta;
}


double GateTreatmentPlanPBSource::PrepareNextTime(
    double current_simulation_time,
    double NumberOfGeneratedEvents)
{
    if (current_simulation_time < fStartTime)
        return fStartTime;

    if (current_simulation_time >= fEndTime)
        return -1;

    double next_time = CalcNextTime(current_simulation_time);

    if (next_time >= fEndTime)
        return -1;

    return next_time;
}


void GateTreatmentPlanPBSource::PrepareNextRun()
{
    GateVSource::PrepareNextRun();
}


// -----------------------------------------------------------------------------
// Primary generation
// -----------------------------------------------------------------------------

void GateTreatmentPlanPBSource::GeneratePrimaries(
    G4Event *event,
    double current_simulation_time)
{
    InitializeThread();

    auto &ll = GetThreadLocalDataTPSource();

    // Select the spot for this event.
    FindNextSpot(event);

    // Configure the pencil-beam source if the spot has changed.
    if (ll.fCurrentSpot != ll.fPreviousSpot)
    {
        ConfigureSingleSpot();
    }

    // Generate the primary vertex.
    ll.fSPS_PB->SetParticleTime(current_simulation_time);

    ll.fSPS_PB->GeneratePrimaryVertex(event);

    // Apply the spot weight to all generated vertices.
    const double weight = fSpotWeight[ll.fCurrentSpot];

    for (int i = 0; i < event->GetNumberOfPrimaryVertex(); ++i)
    {
        event->GetPrimaryVertex(i)->SetWeight(weight);
    }

    if (fSortedSpotGenerationFlag) {
      // we generated an ion from this spot, so we remove it from the vector
      --ll.fNbIonsToGenerate[ll.fCurrentSpot];
  }

    // Remember the spot used for this event.
    ll.fPreviousSpot = ll.fCurrentSpot;
}


// Select the spot corresponding to the current event.

void GateTreatmentPlanPBSource::FindNextSpot(const G4Event *event)
{
    auto &ll = GetThreadLocalDataTPSource();

    if (fSortedSpotGenerationFlag)
    {
      // move to next spot if there are no more particles to generate in the
      // current one
      while ((ll.fCurrentSpot < fTotalNumberOfSpots) &&
           (ll.fNbIonsToGenerate[ll.fCurrentSpot] <= 0)) {
         ll.fCurrentSpot++;
      }
    }
    else
    {
        const double randomValue = ll.fDistriGeneral->fire();

        ll.fCurrentSpot =
            static_cast<int>(fTotalNumberOfSpots * randomValue);

        if (ll.fCurrentSpot >= fTotalNumberOfSpots)
            ll.fCurrentSpot = fTotalNumberOfSpots - 1;
    }

    if (ll.fCurrentSpot < 0 ||
        ll.fCurrentSpot >= fTotalNumberOfSpots)
    {
        Fatal("Invalid spot index selected during primary generation.");
    }
}


// -----------------------------------------------------------------------------
// Pencil-beam source configuration
// -----------------------------------------------------------------------------

void GateTreatmentPlanPBSource::ConfigureSingleSpot()
{
    auto &ll = GetThreadLocalDataTPSource();

    // Energy
    const double energy = fSpotEnergy[ll.fCurrentSpot];
    const double sigmaE = fSigmaEnergy[ll.fCurrentSpot];

    UpdateEnergySPS(energy, sigmaE);

    // Position and rotation
    const G4ThreeVector translation =
        fSpotPosition[ll.fCurrentSpot];

    const G4RotationMatrix rotation =
        fSpotRotation[ll.fCurrentSpot];

    UpdatePositionSPS(translation, rotation);

    // Phase-space parameters
    const std::vector<double> &x_param =
        fPhSpaceX[ll.fCurrentSpot];

    const std::vector<double> &y_param =
        fPhSpaceY[ll.fCurrentSpot];

    ll.fSPS_PB->SetPBSourceParam(x_param, y_param);
}


void GateTreatmentPlanPBSource::UpdatePositionSPS(
    const G4ThreeVector &localTransl,
    const G4RotationMatrix &localRot)
{
    auto &ll = GetThreadLocalDataTPSource();

    // Thread-specific transformation data inherited from GateVSource.
    auto &l = fThreadLocalData.Get();

    l.fGlobalTranslation = localTransl;
    l.fGlobalRotation = localRot;

    // No transformation is required when attached to the world.
    if (fAttachedToVolumeName == "world")
    {
        ll.fSPS_PB->SetSourceRotTransl(
            l.fGlobalTranslation,
            l.fGlobalRotation);

        return;
    }

    // Compute the global transformation.
    ComputeTransformationFromVolumeToWorld(
        fAttachedToVolumeName,
        l.fGlobalTranslation,
        l.fGlobalRotation,
        false);

    ll.fSPS_PB->SetSourceRotTransl(
        l.fGlobalTranslation,
        l.fGlobalRotation);
}


void GateTreatmentPlanPBSource::UpdateEnergySPS(
    double energy,
    double sigma)
{
    auto &ll = GetThreadLocalDataTPSource();

    auto *ene = ll.fSPS_PB->GetEneDist();

    ene->SetEnergyDisType("Gauss");
    ene->SetMonoEnergy(energy);
    ene->SetBeamSigmaInE(sigma);
}


// -----------------------------------------------------------------------------
// Particle initialization
// -----------------------------------------------------------------------------

void GateTreatmentPlanPBSource::InitializeParticle(
    py::dict &user_info)
{
    const std::string pname =
        DictGetStr(user_info, "particle");

    // Ion
    if (pname.rfind("ion", 0) == 0)
    {
        InitializeIon(user_info);
        return;
    }

    // Ordinary particle
    fIsIon = false;

    auto *particleTable = G4ParticleTable::GetParticleTable();

    fParticleDefinition = particleTable->FindParticle(pname);

    if (fParticleDefinition == nullptr)
    {
        Fatal("Cannot find the particle '" + pname + "'.");
    }
}


void GateTreatmentPlanPBSource::InitializeIon(
    py::dict &user_info)
{
    auto u = py::dict(user_info["ion"]);

    fA = DictGetInt(u, "A");
    fZ = DictGetInt(u, "Z");
    fE = DictGetDouble(u, "E");

    fIsIon = true;
}


// -----------------------------------------------------------------------------
// Statistics
// -----------------------------------------------------------------------------

py::list GateTreatmentPlanPBSource::GetGeneratedPrimaries()
{
    py::list n_spot_vec;

    // The counters are worker-local. Aggregating them requires
    // collecting the corresponding data from all workers.

    return n_spot_vec;
}
