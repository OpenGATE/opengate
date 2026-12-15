/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace py = pybind11;

#include <G4ExtrudedSolid.hh>

/*
 The general constructor of G4ExtrudedSolid, with python lists: the polygon
 (x, y) and, per z section, its z, offset (x, y) and scale.
 */
class GateExtrudedSolid : public G4ExtrudedSolid {
public:
  GateExtrudedSolid(const G4String &name,
                    const std::vector<std::pair<G4double, G4double>> &polygon,
                    const std::vector<G4double> &z,
                    const std::vector<std::pair<G4double, G4double>> &offsets,
                    const std::vector<G4double> &scales)
      : G4ExtrudedSolid(name, ToPolygon(polygon),
                        ToSections(z, offsets, scales)) {}

  static std::vector<G4TwoVector>
  ToPolygon(const std::vector<std::pair<G4double, G4double>> &p) {
    std::vector<G4TwoVector> v;
    for (const auto &x : p)
      v.emplace_back(x.first, x.second);
    return v;
  }

  static std::vector<ZSection>
  ToSections(const std::vector<G4double> &z,
             const std::vector<std::pair<G4double, G4double>> &offsets,
             const std::vector<G4double> &scales) {
    if (offsets.size() != z.size() || scales.size() != z.size())
      G4Exception("GateExtrudedSolid", "GateExtrudedSolid0001",
                  FatalErrorInArgument,
                  "z, offsets and scales must have the same length");
    std::vector<ZSection> s;
    for (size_t i = 0; i < z.size(); i++)
      s.emplace_back(z[i], G4TwoVector(offsets[i].first, offsets[i].second),
                     scales[i]);
    return s;
  }
};

void init_G4ExtrudedSolid(py::module &m) {
  py::class_<GateExtrudedSolid, G4VSolid,
             std::unique_ptr<GateExtrudedSolid, py::nodelete>>(
      m, "G4ExtrudedSolid")
      .def(py::init<const G4String &,
                    const std::vector<std::pair<G4double, G4double>> &,
                    const std::vector<G4double> &,
                    const std::vector<std::pair<G4double, G4double>> &,
                    const std::vector<G4double> &>());
}
