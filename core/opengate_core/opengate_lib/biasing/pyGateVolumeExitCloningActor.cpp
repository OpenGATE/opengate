/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeExitCloningActor.h"
#include <pybind11/pybind11.h>

void init_GateVolumeExitCloningActor(py::module &m) {
  py::class_<GateVolumeExitCloningActor,
             std::unique_ptr<GateVolumeExitCloningActor, py::nodelete>,
             GateVActor>(m, "GateVolumeExitCloningActor")
      .def(py::init<py::dict &>())
      .def("GetNumberOfClonedParticles",
           &GateVolumeExitCloningActor::GetNumberOfClonedParticles)
      .def("GetNumberOfClones", &GateVolumeExitCloningActor::GetNumberOfClones)
      .def("GetNumberOfRejectedClones",
           &GateVolumeExitCloningActor::GetNumberOfRejectedClones);
}
