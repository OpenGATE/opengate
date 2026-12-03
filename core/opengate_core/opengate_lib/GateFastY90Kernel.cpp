/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateFastY90Kernel.h"
#include <algorithm>
#include <cmath>
#include <iterator>
#include <numeric>
#include <stdexcept>
#include <utility>

namespace {
template <size_t N>
void MakeCDF(const double (&weights)[N], std::array<double, N> &cdf) {
  std::partial_sum(std::begin(weights), std::end(weights), cdf.begin());
  const auto total = cdf.back();
  if (!std::isfinite(total) || total <= 0)
    throw std::invalid_argument(
        "FastY90 conditional tables must have positive, "
        "finite row sums.");
  for (auto &value : cdf)
    value /= total;
  cdf.back() = 1;
}

template <typename Container>
size_t FindBin(const Container &cdf, double probability) {
  // upper_bound also skips empty bins when probability is exactly zero.
  const auto end = std::end(cdf);
  const auto found = std::upper_bound(std::begin(cdf), end, probability);
  return std::distance(std::begin(cdf), found == end ? end - 1 : found);
}

size_t ConditionalEnergyBin(double energy) {
  return std::min(static_cast<size_t>(energy / 0.02), size_t{99});
}
} // namespace

GateFastY90Tables::GateFastY90Tables(const double *energy, const double *range,
                                     const double *angle,
                                     const double *positronEnergy) {
  std::copy_n(energy, std::size(mEnergyTable), mEnergyTable);
  std::copy_n(positronEnergy, std::size(mPositronEnergyTable),
              mPositronEnergyTable);
  if (!std::is_sorted(std::begin(mPositronEnergyTable),
                      std::end(mPositronEnergyTable)) ||
      *std::rbegin(mPositronEnergyTable) != 1)
    throw std::invalid_argument("FastY90 positron energy CDF must increase "
                                "from a nonnegative value to one.");

  for (size_t i = 0; i < fRangeCDF.size(); ++i) {
    const auto rangeBins = std::size(mRangeTable[i]);
    const auto angleBins = std::size(mAngleTable[i]);
    std::copy_n(range + i * rangeBins, rangeBins, mRangeTable[i]);
    std::copy_n(angle + i * angleBins, angleBins, mAngleTable[i]);
    MakeCDF(mRangeTable[i], fRangeCDF[i]);
    MakeCDF(mAngleTable[i], fAngleCDF[i]);
  }
}

GateFastY90Kernel::GateFastY90Kernel(
    std::shared_ptr<const GateFastY90Tables> tables, double minBremEnergy,
    double positronProbability)
    : fTables(std::move(tables)), fPositronProbability(positronProbability) {
  if (!std::isfinite(minBremEnergy) || minBremEnergy < 0 || minBremEnergy >= 2)
    throw std::invalid_argument("FastY90Source min_brem_energy must be finite "
                                "and in [0, 2 MeV).");
  if (!std::isfinite(positronProbability) || positronProbability < 0 ||
      positronProbability > 1)
    throw std::invalid_argument("FastY90Source positron_probability must be "
                                "finite and in [0, 1].");

  // GATE 9 rounds the cutoff down to a 10 keV bin boundary.
  fFirstEnergyBin = static_cast<int>(minBremEnergy / 0.01);
  const auto &energyTable = fTables->GetEnergyTable();
  std::partial_sum(std::begin(energyTable) + fFirstEnergyBin,
                   std::end(energyTable), fEnergyCDF.begin() + fFirstEnergyBin);
  fBremsstrahlungYield = fEnergyCDF.back();
  if (GetTotalYield() <= 0)
    throw std::invalid_argument("FastY90Source has zero emission yield.");
  if (fBremsstrahlungYield > 0) {
    for (auto &value : fEnergyCDF)
      value /= fBremsstrahlungYield;
    fEnergyCDF.back() = 1;
  }
}

bool GateFastY90Kernel::IsPositron(double probability) const {
  return probability < fPositronProbability / GetTotalYield();
}

double GateFastY90Kernel::SampleBremsstrahlungEnergy(double probability,
                                                     double binFraction) const {
  return (FindBin(fEnergyCDF, probability) + binFraction) * 0.01;
}

double GateFastY90Kernel::SamplePositronEnergy(double probability) const {
  // The positron table is already a CDF and GATE 9 samples integer keV.
  const auto &cdf = fTables->GetPositronEnergyTable();
  const auto found =
      std::lower_bound(std::begin(cdf), std::end(cdf), probability);
  return std::distance(std::begin(cdf), found) * 0.001;
}

double GateFastY90Kernel::SampleRange(double energy, double probability,
                                      double binFraction) const {
  const auto &cdf = fTables->fRangeCDF[ConditionalEnergyBin(energy)];
  return (FindBin(cdf, probability) + binFraction) * 0.1;
}

double GateFastY90Kernel::SampleAngle(double energy, double probability,
                                      double binFraction) const {
  const auto &cdf = fTables->fAngleCDF[ConditionalEnergyBin(energy)];
  return (FindBin(cdf, probability) + binFraction) * std::acos(-1.0) / 180;
}
