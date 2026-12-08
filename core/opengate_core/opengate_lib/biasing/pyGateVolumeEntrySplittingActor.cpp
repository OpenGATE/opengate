/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeEntrySplittingActor.h"
#include <pybind11/pybind11.h>

void init_GateVolumeEntrySplittingActor(py::module &m) {
  py::class_<GateVolumeEntrySplittingActor,
             std::unique_ptr<GateVolumeEntrySplittingActor, py::nodelete>,
             GateVActor>(m, "GateVolumeEntrySplittingActor")
      .def(py::init<py::dict &>())
      .def("GetNumberOfSplitParticles",
           &GateVolumeEntrySplittingActor::GetNumberOfSplitParticles);
}
