/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateFastY90Kernel.h"
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

namespace py = pybind11;

namespace {
using TableArray =
    py::array_t<double, py::array::c_style | py::array::forcecast>;

void CheckWeights(const TableArray &table) {
  if (!std::all_of(
          table.data(), table.data() + table.size(),
          [](double weight) { return std::isfinite(weight) && weight >= 0; }))
    throw py::value_error(
        "FastY90 tables must contain finite, nonnegative values");
}

std::shared_ptr<GateFastY90Tables>
MakeTables(const TableArray &energy, const TableArray &range,
           const TableArray &angle, const TableArray &positronEnergy) {
  if (energy.ndim() != 1 || energy.shape(0) != 200 || range.ndim() != 2 ||
      range.shape(0) != 100 || range.shape(1) != 120 || angle.ndim() != 2 ||
      angle.shape(0) != 100 || angle.shape(1) != 180 ||
      positronEnergy.ndim() != 1 || positronEnergy.shape(0) != 738)
    throw py::value_error("FastY90 tables must have shapes (200,), (100, 120), "
                          "(100, 180), and (738,)");
  CheckWeights(energy);
  CheckWeights(range);
  CheckWeights(angle);
  CheckWeights(positronEnergy);
  return std::make_shared<GateFastY90Tables>(
      energy.data(), range.data(), angle.data(), positronEnergy.data());
}

template <std::size_t N>
py::array_t<double> CopyTable(const double (&values)[N]) {
  py::array_t<double> copy(static_cast<py::ssize_t>(N));
  std::copy(values, values + N, copy.mutable_data());
  return copy;
}

template <std::size_t Rows, std::size_t Cols>
py::array_t<double> CopyTable(const double (&values)[Rows][Cols]) {
  py::array_t<double> copy(
      {static_cast<py::ssize_t>(Rows), static_cast<py::ssize_t>(Cols)});
  for (std::size_t row = 0; row < Rows; ++row)
    std::copy(values[row], values[row] + Cols,
              copy.mutable_data() + row * Cols);
  return copy;
}
} // namespace

void init_GateFastY90Kernel(py::module &m) {
  py::class_<GateFastY90Tables, std::shared_ptr<GateFastY90Tables>>(
      m, "GateFastY90Tables")
      .def(py::init(&MakeTables))
      .def("GetTables", [](const GateFastY90Tables &source) {
        py::dict tables;
        tables["mEnergyTable"] = CopyTable(source.GetEnergyTable());
        tables["mRangeTable"] = CopyTable(source.GetRangeTable());
        tables["mAngleTable"] = CopyTable(source.GetAngleTable());
        tables["mPositronEnergyTable"] =
            CopyTable(source.GetPositronEnergyTable());
        return tables;
      });

  py::class_<GateFastY90Kernel>(m, "GateFastY90Kernel")
      .def(py::init<std::shared_ptr<GateFastY90Tables>, double, double>(),
           py::arg("tables").none(false), py::arg("min_brem_energy") = 0.0,
           py::arg("positron_probability") = 3.186e-5)
      .def("GetBremsstrahlungYield", &GateFastY90Kernel::GetBremsstrahlungYield)
      .def("GetTotalYield", &GateFastY90Kernel::GetTotalYield)
      .def("GetEffectiveMinBremEnergy",
           &GateFastY90Kernel::GetEffectiveMinBremEnergy)
      .def("IsPositron", &GateFastY90Kernel::IsPositron)
      .def("SampleBremsstrahlungEnergy",
           &GateFastY90Kernel::SampleBremsstrahlungEnergy)
      .def("SamplePositronEnergy", &GateFastY90Kernel::SamplePositronEnergy)
      .def("SampleRange", &GateFastY90Kernel::SampleRange)
      .def("SampleAngle", &GateFastY90Kernel::SampleAngle);
}
