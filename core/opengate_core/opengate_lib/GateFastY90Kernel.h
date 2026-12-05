/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateFastY90Kernel_h
#define GateFastY90Kernel_h

#include <array>
#include <memory>

class GateFastY90Tables {
public:
  GateFastY90Tables(const double *energy, const double *range,
                    const double *angle, const double *positronEnergy);

  const auto &GetEnergyTable() const { return mEnergyTable; }
  const auto &GetRangeTable() const { return mRangeTable; }
  const auto &GetAngleTable() const { return mAngleTable; }
  const auto &GetPositronEnergyTable() const { return mPositronEnergyTable; }

private:
  friend class GateFastY90Kernel;

  double mEnergyTable[200];
  double mRangeTable[100][120];
  double mAngleTable[100][180];
  double mPositronEnergyTable[738];
  std::array<std::array<double, 120>, 100> fRangeCDF;
  std::array<std::array<double, 180>, 100> fAngleCDF;
};

// Numerical kernel from GATE 9.4.1 GateSourceFastY90. Energies are in MeV,
// distances in mm and angles in radians, independently of Geant4's unit system.
// The sampling arguments are independent uniform variates in [0, 1).
class GateFastY90Kernel {
public:
  explicit GateFastY90Kernel(std::shared_ptr<const GateFastY90Tables> tables,
                             double minBremEnergy = 0,
                             double positronProbability = 3.186e-5);

  double GetBremsstrahlungYield() const { return fBremsstrahlungYield; }
  double GetTotalYield() const {
    return fBremsstrahlungYield + fPositronProbability;
  }
  double GetEffectiveMinBremEnergy() const { return fFirstEnergyBin * 0.01; }
  bool IsPositron(double probability) const;
  double SampleBremsstrahlungEnergy(double probability,
                                    double binFraction) const;
  double SamplePositronEnergy(double probability) const;
  double SampleRange(double energy, double probability,
                     double binFraction) const;
  double SampleAngle(double energy, double probability,
                     double binFraction) const;

private:
  std::shared_ptr<const GateFastY90Tables> fTables;
  std::array<double, 200> fEnergyCDF{};
  int fFirstEnergyBin;
  double fBremsstrahlungYield;
  double fPositronProbability;
};

#endif
