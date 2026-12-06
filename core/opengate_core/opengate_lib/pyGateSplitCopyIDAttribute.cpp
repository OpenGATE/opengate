/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateSplitCopyIDAttribute.h"
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

void init_GateSplitCopyIDAttribute(py::module &m) {
  py::class_<GateSplitCopyIDAttribute, GateVAuxiliaryAttribute>(
      m, "GateSplitCopyIDAttribute")
      .def(py::init<py::dict &>());
}
