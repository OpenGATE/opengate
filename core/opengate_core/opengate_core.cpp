/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */
#define PYBIND11_NO_ASSERT_GIL_HELD_INCREF_DECREF

#include "g4_bindings/GateConfiguration.h"
#include <pybind11/pybind11.h>

namespace py = pybind11;

// management
void init_G4ThreeVector(py::module &);

void init_G4AffineTransform(py::module &);

void init_G4String(py::module &);

void init_G4RotationMatrix(py::module &);

void init_G4Transform3D(py::module &);

void init_G4UnitsTable(py::module &);

void init_G4Threading(py::module &);
void init_GateTrackDataSlotRegistry(py::module &);

// CLHEP
void init_Randomize(py::module &);

// materials
void init_G4NistManager(py::module &);

void init_G4Material(py::module &);

void init_G4MaterialCutsCouple(py::module &);

void init_G4Element(py::module &);

void init_G4Isotope(py::module &);

void init_G4IonisParamMat(py::module &);

void init_G4MaterialPropertiesTable(py::module &);

void init_GateMaterialMuHandler(py::module &);

// surfaces

void init_G4OpticalSurface(py::module &);

void init_G4LogicalBorderSurface(py::module &);

// run
void init_G4RunManager(py::module &);

void init_WrappedG4RunManager(py::module &);

void init_G4RunManagerFactory(py::module &);

void init_G4MTRunManager(py::module &);

void init_WrappedG4MTRunManager(py::module &);

void init_G4StateManager(py::module &);

void init_G4VUserDetectorConstruction(py::module &);

void init_G4VUserParallelWorld(py::module &);

void init_G4VUserPhysicsList(py::module &);

void init_G4ParallelWorldPhysics(py::module &);

void init_G4VModularPhysicsList(py::module &);

void init_G4VPhysicsConstructor(py::module &);
void init_G4PhysicsListHelper(py::module &);

void init_G4PhysicsFreeVector(py::module &);

void init_G4VUserPrimaryGeneratorAction(py::module &);

void init_G4VUserActionInitialization(py::module &);

void init_G4Run(py::module &);

void init_G4UserRunAction(py::module &);

void init_G4Event(py::module &);

void init_G4PrimaryVertex(py::module &);

void init_G4UserEventAction(py::module &);

void init_G4UserTrackingAction(py::module &);

void init_G4UserStackingAction(py::module &);

void init_G4UserSteppingAction(py::module &);

void init_G4Track(py::module &);

void init_G4Step(py::module &);

void init_G4StepPoint(py::module &);

// Geant4-DNA

void init_G4VUserChemistryList(py::module &);

void init_G4MoleculeTable(py::module &);

void init_G4MoleculeCounterTimeComparer(py::module &);

void init_G4MoleculeCounter(py::module &);

void init_G4MoleculeReactionCounter(py::module &);

void init_G4MoleculeCounterManager(py::module &);

void init_G4DNAChemistryManager(py::module &);
void init_G4DNAScavengerMaterial(py::module &);
void init_G4DNAScavengerProcess(py::module &);

void init_G4Scheduler(py::module &);

void init_G4UserTimeStepAction(py::module &);

void init_G4ITTrackingInteractivity(py::module &);

// processes/electromagnetic/utils

void init_G4EmParameters(py::module &);

void init_G4PixeCrossSectionHandler(py::module &);

void init_G4PixeShellDataSet(py::module &);

void init_G4IInterpolator(py::module &);

void init_G4LinInterpolator(py::module &);

void init_G4DataVector(py::module &);

// processes/hadronic/models/radioactive_decay

void init_G4RadioactiveDecay(py::module &);

// processes/cuts

void init_G4VProcess(py::module &);

void init_G4ProcessTable(py::module &);

void init_G4ProcessVector(py::module &);

void init_G4VRestDiscreteProcess(py::module &);

void init_G4ProcessManager(py::module &);

void init_G4ProductionCutsTable(py::module &);

void init_G4ProductionCuts(py::module &);

void init_G4UserLimits(py::module &);

void init_G4StepLimiterPhysics(py::module &);

void init_G4StepLimiter(py::module &);

void init_G4UserSpecialCuts(py::module &);

// geometry/management

void init_G4VSolid(py::module &);

void init_G4VPhysicalVolume(py::module &);

void init_G4PVReplica(py::module &);

void init_G4PVParameterised(py::module &);

void init_G4VNestedParameterisation(py::module &);

void init_G4VVolumeMaterialScanner(py::module &);

void init_G4VPVParameterisation(py::module &);

void init_G4LogicalVolume(py::module &);

void init_G4LogicalVolumeStore(py::module &);

void init_G4PhysicalVolumeStore(py::module &);

void init_G4GeometryManager(py::module &);

void init_G4Region(py::module &);

void init_G4RegionStore(py::module &);

void init_G4FieldManager(py::module &);

void init_G4Field(py::module &);

void init_G4MagneticField(py::module &);

void init_G4ElectroMagneticField(py::module &);

void init_G4ElectricField(py::module &);

void init_G4UniformMagField(py::module &);

void init_G4QuadrupoleMagField(py::module &);

void init_G4SextupoleMagField(py::module &);

void init_G4UniformElectricField(py::module &);

void init_G4EquationOfMotion(py::module &);

void init_G4Mag_EqRhs(py::module &);

void init_G4Mag_UsualEqRhs(py::module &);

void init_G4EqMagElectricField(py::module &);

void init_G4MagIntegratorStepper(py::module &);

void init_G4MagErrorStepper(py::module &);

void init_G4ClassicalRK4(py::module &);

void init_G4DormandPrince745(py::module &);

void init_G4DormandPrinceRK56(py::module &);

void init_G4DormandPrinceRK78(py::module &);

void init_G4BogackiShampine23(py::module &);

void init_G4BogackiShampine45(py::module &);

void init_G4CashKarpRKF45(py::module &);

void init_G4NystromRK4(py::module &);

void init_G4ExactHelixStepper(py::module &);

void init_G4VIntegrationDriver(py::module &);

void init_G4MagInt_Driver(py::module &);

void init_G4ChordFinder(py::module &);

void init_GateMagneticField(py::module &);
void init_GateElectroMagneticField(py::module &);
void init_GateUniformElectroMagneticField(py::module &);
void init_GateGridInterpolator(py::module &);
void init_GateMappedMagneticField(py::module &);
void init_GateMappedElectricField(py::module &);
void init_GateMappedElectroMagneticField(py::module &);

// geometry/solids
void init_G4Box(py::module &);

void init_G4Ellipsoid(py::module &);

void init_G4Polyhedra(py::module &);

void init_G4ExtrudedSolid(py::module &);

void init_G4Sphere(py::module &);

void init_G4Trap(py::module &);

void init_G4Tubs(py::module &);

void init_G4Cons(py::module &);

void init_G4Trd(py::module &);

void init_G4MultiUnion(py::module &);

void init_G4SubtractionSolid(py::module &);

void init_G4UnionSolid(py::module &);

void init_G4IntersectionSolid(py::module &);

void init_G4VFacet(py::module &m);

void init_G4TessellatedSolid(py::module &m);

void init_G4TriangularFacet(py::module &m);

void init_G4QuadrangularFacet(py::module &m);

// Added binding declaration: expose Geant4's single tetrahedron solid
// (G4Tet) to Python. This is distinct from the OpenGATE tetrahedral mesh
// builder declared below.
void init_G4Tet(py::module &);

// geometry/volume
void init_G4PVPlacement(py::module &);

void init_G4TouchableHistory(py::module &);

void init_G4NavigationHistory(py::module &);

void init_G4Navigator(py::module &);

void init_G4AssemblyVolume(py::module &);

// specific to python
void init_G4PhysicsLists(py::module &);

void init_G4PhysListFactory(py::module &);

// event
void init_G4ParticleGun(py::module &);

void init_G4VPrimaryGenerator(py::module &);

void init_G4SPSPosDistribution(py::module &);

void init_GateSPSPosDistribution(py::module &);

void init_GateSPSVoxelsPosDistribution(py::module &);

void init_G4SPSAngDistribution(py::module &);

void init_G4SPSRandomGenerator(py::module &);

void init_G4SPSEneDistribution(py::module &);

void init_G4SingleParticleSource(py::module &);

// particles/management
void init_G4ParticleTable(py::module &);

void init_G4ParticleDefinition(py::module &);

void init_G4Ions(py::module &);

void init_G4IonTable(py::module &);

void init_G4DecayTable(py::module &);

void init_G4VDecayChannel(py::module &);

// tracking
void init_G4VSteppingVerbose(py::module &);

// digit_hits
void init_G4VPrimitiveScorer(py::module &);

// intercoms
void init_G4UImanager(py::module &);

void init_G4UIsession(py::module &);

// visualisation/management

void init_G4VisManager(py::module &);

void init_G4VisExecutive(py::module &);

// graphics_rep

void init_G4VisAttributes(py::module &);

// interfaces

void init_G4UIExecutive(py::module &);

void init_G4UIQt(py::module &);

void init_QMainWindow(py::module &);

// Gate
void init_GateCheckDeex(py::module &);
void init_GateCheckEmModel(py::module &);

void init_GateInfo(py::module &);

void init_GateUserLimitsPhysics(py::module &);

void init_GateVActor(py::module &);

void init_GateVChemistryActor(py::module &);
void init_GateChemistryController(py::module &);
void init_GateChemistryWorld(py::module &);

void init_GateWeightedEdepActor(py::module &);

void init_GateActorManager(py::module &);

// Gate filters
void init_GateVFilter(py::module &);

void init_GatePrimaryScatterFilter(py::module &);

void init_GateTrackCreatorProcessFilter(py::module &);

void init_GateBooleanFilter(py::module &);

void init_GateAttributeComparisonFilter(py::module &);

// Added filter binding declaration: select steps by the copy number of their
// pre-step touchable.
void init_GateCopyNumberFilter(py::module &);

// Added OpenGATE geometry binding declaration: build a parameterised
// tetrahedral mesh from TetGen .node and .ele files.
void init_GateTetrahedralMesh(py::module &);

// Gate actors
void init_GateDoseActor(py::module &m);

void init_GateDebugActor(py::module &m);

void init_GateVoxelizedPromptGammaTLEActor(py::module &m);

void init_GateVoxelizedPromptGammaAnalogActor(py::module &m);

void init_GateFluenceActor(py::module &m);

void init_GateLETActor(py::module &m);

void init_GateProductionAndStoppingActor(py::module &m);

void init_GateBeamQualityActor(py::module &m);

void init_GateEmCalculatorActor(py::module &m);

void init_GateARFActor(py::module &m);

void init_GateARFTrainingDatasetActor(py::module &m);

void init_GateKillActor(py::module &);

void init_GateKillAccordingProcessesActor(py::module &);

void init_GateKillNonInteractingParticleActor(py::module &);

void init_GateKillAccordingParticleNameActor(py::module &);

void init_GateDepositedChargeActor(py::module &);

void init_GateAttenuationImageActor(py::module &);

void init_itk_image(py::module &);

void init_GateImageNestedParameterisation(py::module &);

void init_GateImageRegularParameterisation(py::module &);

void init_GateRepeatParameterisation(py::module &);

void init_GateRunAction(py::module &);

void init_GateEventAction(py::module &);

void init_GateTrackingAction(py::module &);

void init_GateSteppingAction(py::module &);

void init_GateStackingAction(py::module &);

void init_GateTimeStepAction(py::module &);

void init_GateITTrackingInteractivity(py::module &);

void init_GateChemicalCountingActor(py::module &);

void init_GateVAuxiliaryAttribute(py::module &);

void init_GateInteractionCounterAttribute(py::module &);

void init_GateUnscatteredPrimaryAttribute(py::module &);

void init_GateSplitCopyIDAttribute(py::module &);

void init_GateLastInteractionPositionInVolumeAttribute(py::module &);

void init_GateLastProcessDefinedStepInVolumeAttribute(py::module &);

void init_GateProcessDefinedStepInVolumeAttribute(py::module &);

void init_GateParticleAncestorAttribute(py::module &);

void init_GateSimulationStatisticsActor(py::module &);

void init_GatePhaseSpaceActor(py::module &);

// biasing
void init_GateBOptrBremSplittingActor(py::module &m);

void init_GateGammaFreeFlightOptrActor(py::module &m);

void init_GateScatterSplittingFreeFlightOptrActor(py::module &m);

void init_G4VBiasingOperator(py::module &m);

void init_GateTLEDoseActor(py::module &m);

void init_GateLastVertexInteractionSplittingActor(py::module &m);

void init_GateVolumeEntrySplittingActor(py::module &m);

void init_GateVolumeExitCloningActor(py::module &m);

// Gate digit
void init_GateVDigitizerWithOutputActor(py::module &);

void init_GateHitsCollectionActor(py::module &);

void init_GateHitsAdderActor(py::module &);

void init_GateDigitizerDeadTimeActor(py::module &);

void init_GateDigitizerPileupActor(py::module &);

void init_GateDigitizerReadoutActor(py::module &m);

void init_GateDigitizerChargeInductionActor(py::module &m);

void init_GateDigitizerBlurringActor(py::module &m);

void init_GateDigitizerEfficiencyActor(py::module &m);

void init_GateDigitizerSpatialBlurringActor(py::module &m);

void init_GateDigitizerEnergyWindowsActor(py::module &m);

void init_GateDigiAttributeLastProcessDefinedStepInVolumeActor(py::module &m);

void init_GateDigiAttributeProcessDefinedStepInVolumeActor(py::module &m);

void init_GateDigitizerProjectionActor(py::module &m);

void init_GateCoincidenceSorterActor(py::module &m);

void init_GateDigiAttributeManager(py::module &m);

void init_GateVDigiAttribute(py::module &m);

void init_GateUniqueVolumeIDManager(py::module &);

void init_GateUniqueVolumeID(py::module &);

void init_GateGeometryUtils(py::module &);

// Gate source
void init_GateVSource(py::module &);

void init_GateLastVertexSource(py::module &);

void init_GateSourceManager(py::module &);

void init_GateGenericSource(py::module &);

void init_GateDebugSource(py::module &);

void init_GateTreatmentPlanPBSource(py::module &);

void init_GateTemplateSource(py::module &);

void init_GatePencilBeamSource(py::module &m);

void init_GateVoxelSource(py::module &);

void init_GateFastY90Source(py::module &);
void init_GateFastY90Kernel(py::module &);

void init_GateVoxelizedPromptGammaTLESource(py::module &);

void init_GateGANSource(py::module &);

void init_GatePhaseSpaceSource(py::module &);

void init_GateGANPairSource(py::module &);

void init_GateWindowTurboSource(py::module &);

void init_GateVoxelWTSource(py::module &);

// Gate misc

void init_GateExceptionHandler(py::module &);

void init_GateNTuple(py::module &);

void init_GateHelpers(py::module &);

void init_GateVolumeVoxelizer(py::module &);

void init_GateImageBox(py::module &m);

void init_GateImageMaskSolid(py::module &m);

PYBIND11_MODULE(opengate_core, m) {

  init_G4ThreeVector(m);
  init_G4AffineTransform(m);
  init_G4String(m);
  init_G4RotationMatrix(m);
  init_G4Transform3D(m);
  init_G4UnitsTable(m);
  init_G4Threading(m);
  init_GateTrackDataSlotRegistry(m);

  init_Randomize(m);

  init_G4NistManager(m);
  init_G4Material(m);
  init_G4MaterialCutsCouple(m);
  init_G4Element(m);
  init_G4Isotope(m);
  init_G4IonisParamMat(m);
  init_G4MaterialPropertiesTable(m);
  init_GateMaterialMuHandler(m);

  init_G4VSteppingVerbose(m);

  init_G4RunManager(m);
  init_WrappedG4RunManager(m);
  init_G4MTRunManager(m);
  init_WrappedG4MTRunManager(m);
  init_G4RunManagerFactory(m);
  init_G4StateManager(m);
  init_G4VUserDetectorConstruction(m);

  init_G4VUserPhysicsList(m);
  init_G4VPhysicsConstructor(m);
  init_G4VModularPhysicsList(m);
  init_G4PhysListFactory(m);
  init_G4PhysicsListHelper(m);
  init_G4PhysicsFreeVector(m);

  init_G4VUserParallelWorld(m);
  init_G4ParallelWorldPhysics(m);

  init_G4VUserPrimaryGeneratorAction(m);
  init_G4VUserActionInitialization(m);
  init_G4Run(m);
  init_G4UserRunAction(m);

  init_G4Event(m);
  init_G4PrimaryVertex(m);
  init_G4UserEventAction(m);
  init_G4UserTrackingAction(m);
  init_G4UserStackingAction(m);
  init_G4VProcess(m);
  init_G4StepPoint(m);
  init_G4Track(m);
  init_G4Step(m);
  init_G4UserSteppingAction(m);

  init_G4ParticleTable(m);
  init_G4ParticleDefinition(m);
  init_G4Ions(m);
  init_G4IonTable(m);
  init_G4DecayTable(m);
  init_G4VDecayChannel(m);

  init_G4VUserChemistryList(m);
  init_G4MoleculeTable(m);
  init_G4MoleculeCounterTimeComparer(m);
  init_G4MoleculeCounter(m);
  init_G4MoleculeReactionCounter(m);
  init_G4MoleculeCounterManager(m);
  init_G4DNAChemistryManager(m);
  init_G4DNAScavengerMaterial(m);
  init_G4DNAScavengerProcess(m);
  init_G4Scheduler(m);
  init_G4UserTimeStepAction(m);
  init_G4ITTrackingInteractivity(m);

  init_G4VSolid(m);
  init_G4VFacet(m);
  init_G4VPhysicalVolume(m);
  init_G4PVReplica(m);
  init_G4VVolumeMaterialScanner(m);
  init_G4PVParameterised(m);
  init_G4VPVParameterisation(m);
  init_G4VNestedParameterisation(m);
  init_G4LogicalVolume(m);
  init_G4LogicalVolumeStore(m);
  init_G4PhysicalVolumeStore(m);
  init_G4GeometryManager(m);

  init_G4OpticalSurface(m);
  init_G4LogicalBorderSurface(m);

  init_G4Region(m);
  init_G4RegionStore(m);

  init_G4FieldManager(m);
  init_G4Field(m);
  init_G4MagneticField(m);
  init_G4ElectroMagneticField(m);
  init_G4ElectricField(m);
  init_G4UniformMagField(m);
  init_G4QuadrupoleMagField(m);
  init_G4SextupoleMagField(m);
  init_G4UniformElectricField(m);
  init_G4EquationOfMotion(m);
  init_G4Mag_EqRhs(m);
  init_G4Mag_UsualEqRhs(m);
  init_G4EqMagElectricField(m);
  init_G4MagIntegratorStepper(m);
  init_G4MagErrorStepper(m);
  init_G4ClassicalRK4(m);
  init_G4DormandPrince745(m);
  init_G4DormandPrinceRK56(m);
  init_G4DormandPrinceRK78(m);
  init_G4BogackiShampine23(m);
  init_G4BogackiShampine45(m);
  init_G4CashKarpRKF45(m);
  init_G4NystromRK4(m);
  init_G4ExactHelixStepper(m);
  init_G4VIntegrationDriver(m);
  init_G4MagInt_Driver(m);
  init_G4ChordFinder(m);
  init_GateMagneticField(m);
  init_GateElectroMagneticField(m);
  init_GateUniformElectroMagneticField(m);
  init_GateGridInterpolator(m);
  init_GateMappedMagneticField(m);
  init_GateMappedElectricField(m);
  init_GateMappedElectroMagneticField(m);

  init_G4Box(m);
  init_G4Ellipsoid(m);
  init_G4Polyhedra(m);
  init_G4ExtrudedSolid(m);
  init_G4Sphere(m);
  init_G4Trap(m);
  init_G4Tubs(m);
  init_G4Cons(m);
  init_G4Trd(m);
  init_G4MultiUnion(m);
  init_G4SubtractionSolid(m);
  init_G4UnionSolid(m);
  init_G4IntersectionSolid(m);
  init_G4TessellatedSolid(m);
  init_G4TriangularFacet(m);
  init_G4QuadrangularFacet(m);

  // Added module registration: make g4.G4Tet and its helper binding available
  // after importing opengate_core.
  init_G4Tet(m);

  init_G4PVPlacement(m);
  init_G4TouchableHistory(m);
  init_G4NavigationHistory(m);
  init_G4Navigator(m);
  init_G4AssemblyVolume(m);

  init_G4PhysicsLists(m);
  init_G4EmParameters(m);
  init_G4PixeCrossSectionHandler(m);
  init_G4PixeShellDataSet(m);
  init_G4IInterpolator(m);
  init_G4LinInterpolator(m);
  init_G4DataVector(m);

  init_G4VBiasingOperator(m);
  init_G4ProcessManager(m);
  init_G4ProcessTable(m);
  init_G4ProcessVector(m);
  init_G4VRestDiscreteProcess(m);

  init_G4ProductionCuts(m);
  init_G4ProductionCutsTable(m);
  init_G4UserLimits(m);
  init_G4StepLimiter(m);
  init_G4StepLimiterPhysics(m);
  init_G4UserSpecialCuts(m);

  init_G4RadioactiveDecay(m); // must be after init_G4VRestDiscreteProcess

  init_G4VPrimaryGenerator(m);
  init_G4ParticleGun(m);
  init_G4SPSPosDistribution(m);
  init_G4SPSAngDistribution(m);
  init_G4SPSRandomGenerator(m);
  init_G4SPSEneDistribution(m);
  init_G4SingleParticleSource(m);

  init_G4VPrimitiveScorer(m);

  init_G4UImanager(m);
  init_G4UIsession(m);

  init_G4VisManager(m);
  init_G4VisExecutive(m);
  init_G4VisAttributes(m);

  // interfaces
#if USE_VISU > 0
  init_QMainWindow(m);
  init_G4UIExecutive(m);
  init_G4UIQt(m);
#endif

  // Gate
  init_GateCheckDeex(m);
  init_GateCheckEmModel(m);
  init_GateInfo(m);
  init_GateUserLimitsPhysics(m);
  init_GateVActor(m);
  init_GateVChemistryActor(m);
  init_GateChemistryController(m);
  init_GateChemistryWorld(m);
  init_GateWeightedEdepActor(m);
  init_GateActorManager(m);
  init_GateVFilter(m);
  init_GatePrimaryScatterFilter(m);
  init_GateTrackCreatorProcessFilter(m);
  init_GateBooleanFilter(m);
  init_GateAttributeComparisonFilter(m);

  // Added module registration: expose g4.GateCopyNumberFilter to the Python
  // CopyNumberFilter wrapper in opengate/actors/filters.py.
  init_GateCopyNumberFilter(m);

  // Added module registration: expose the TetGen-based parameterised mesh
  // builders implemented in opengate_lib.
  init_GateTetrahedralMesh(m);

  init_itk_image(m);
  init_GateImageNestedParameterisation(m);
  init_GateImageRegularParameterisation(m);
  init_GateRepeatParameterisation(m);
  init_GateVSource(m);
  init_GateLastVertexSource(m);
  init_GateSourceManager(m);
  init_GateGenericSource(m);
  init_GateDebugSource(m);
  init_GateTreatmentPlanPBSource(m);
  init_GateTemplateSource(m);
  init_GatePencilBeamSource(m);
  init_GateVoxelSource(m);
  init_GateFastY90Kernel(m);
  init_GateFastY90Source(m);
  init_GateVoxelizedPromptGammaTLESource(m);
  init_GateGANSource(m);
  init_GatePhaseSpaceSource(m);
  init_GateGANPairSource(m);
  init_GateWindowTurboSource(m);
  init_GateVoxelWTSource(m);
  init_GateSPSPosDistribution(m);
  init_GateSPSVoxelsPosDistribution(m);
  init_GateRunAction(m);
  init_GateEventAction(m);
  init_GateTrackingAction(m);
  init_GateSteppingAction(m);
  init_GateStackingAction(m);
  init_GateTimeStepAction(m);
  init_GateITTrackingInteractivity(m);
  init_GateChemicalCountingActor(m);
  init_GateVAuxiliaryAttribute(m);
  init_GateInteractionCounterAttribute(m);
  init_GateUnscatteredPrimaryAttribute(m);
  init_GateSplitCopyIDAttribute(m);
  init_GateLastInteractionPositionInVolumeAttribute(m);
  init_GateLastProcessDefinedStepInVolumeAttribute(m);
  init_GateProcessDefinedStepInVolumeAttribute(m);
  init_GateParticleAncestorAttribute(m);

  init_GateDoseActor(m);
  init_GateDebugActor(m);
  init_GateTLEDoseActor(m);
  init_GateVoxelizedPromptGammaTLEActor(m);
  init_GateVoxelizedPromptGammaAnalogActor(m);
  init_GateFluenceActor(m);
  init_GateLETActor(m);
  init_GateProductionAndStoppingActor(m);
  init_GateBeamQualityActor(m);
  init_GateEmCalculatorActor(m);
  init_GateSimulationStatisticsActor(m);

  init_GateBOptrBremSplittingActor(m);
  init_GateLastVertexInteractionSplittingActor(m);
  init_GateVolumeEntrySplittingActor(m);
  init_GateVolumeExitCloningActor(m);
  init_GateGammaFreeFlightOptrActor(m);
  init_GateScatterSplittingFreeFlightOptrActor(m);

  init_GatePhaseSpaceActor(m);
  init_GateHitsCollectionActor(m);
  init_GateVDigitizerWithOutputActor(m);
  init_GateDigiAttributeManager(m);
  init_GateVDigiAttribute(m);
  init_GateHitsAdderActor(m);
  init_GateDigitizerDeadTimeActor(m);
  init_GateDigitizerPileupActor(m);
  init_GateDigitizerReadoutActor(m);
  init_GateDigitizerChargeInductionActor(m);
  init_GateDigitizerBlurringActor(m);
  init_GateDigitizerEfficiencyActor(m);
  init_GateDigitizerSpatialBlurringActor(m);
  init_GateDigitizerEnergyWindowsActor(m);
  init_GateDigitizerProjectionActor(m);
  init_GateDigiAttributeLastProcessDefinedStepInVolumeActor(m);
  init_GateCoincidenceSorterActor(m);
  init_GateDigiAttributeProcessDefinedStepInVolumeActor(m);

  init_GateARFActor(m);
  init_GateARFTrainingDatasetActor(m);
  init_GateKillActor(m);
  init_GateKillAccordingProcessesActor(m);
  init_GateKillNonInteractingParticleActor(m);
  init_GateKillAccordingParticleNameActor(m);
  init_GateDepositedChargeActor(m);
  init_GateAttenuationImageActor(m);
  init_GateExceptionHandler(m);
  init_GateNTuple(m);
  init_GateHelpers(m);
  init_GateVolumeVoxelizer(m);
  init_GateUniqueVolumeIDManager(m);
  init_GateUniqueVolumeID(m);
  init_GateGeometryUtils(m);
  init_GateImageBox(m);
  init_GateImageMaskSolid(m);
}
