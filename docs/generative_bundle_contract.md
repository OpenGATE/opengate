# Generative model bundle contract

This document provides detailed information about the usage of the `DigitizerOpticalGenerativeActor` in combination with a generative model.

Status: `schema_version: 3`.

## General Information about the Actor
The `DigitizerOpticalGenerativeActor` aims to replace time-consuming optical photon tracking with a faster alternative based on generative AI models. Instead of tracking the optical photons through the sensitive volume until they reach a sensor surface (e.g., a SiPM), the model allows direct generation of individual optical photons being detected at the sensor. To do so, the model is conditioned on the spatial location where an energy deposition has occurred inside the sensitive volume. In order to collect the relevant information about hits recorded in the sensitive volume the `DigitizerHitsCollectionActor` can be used before the `DigitizerOpticalGenerativeActor`.

### Reference Frame
To correctly reproduce light-sharing characteristics and similar effects, a generative model typically replaces the optical photon transport of the whole detector, which might be an array of multiple scintillation crystals. The volume which encloses the whole detector is in the following text called module. The actor takes the mother volume of the volume a hit is recorded in as the module, so the crystals have to be placed directly inside the module volume. Spatial positions that are exchanged between the model and the actor are given in the **module-local** frame, with the origin being in the iso-center of the module. For an array with N*N scintillation crystals and N being an odd number, the module's iso-center therefore coincides with the iso-center of the central crystal. Even if the model represents a monolithic detector, the user needs to define the module volume which might be matching with the crystal volume. The reason is that the actor requires `PostPositionLocalModule` on its input collection in order to extract the condition forwarded to the model.

### Number of Photons

The model does not decide how many photons a hit emits, the actor does. It draws the count the same way `G4Scintillation` does in a full optical simulation: the mean is `TotalEnergyDeposit × SCINTILLATIONYIELD`, and for a mean above 10 the count comes from a Gaussian of width `RESOLUTIONSCALE × √mean`, below that from a Poisson distribution. Both values are read from `optical_properties_file` for the material of the attached volume, so the photon statistics match a full simulation with the same material database. The model then only has to describe where each photon ends up.

Due to geometric efficiency, not all emitted photons reach the sensor surface. If the bundle holds an efficiency map, the actor uses the map to draw from a binomial distribution the number of photons reaching the sensor.

### Inputs

How the conditioning reaches the model depends on `batch.input_mode`.

With `input_mode: "scalar"` the model is called once per hit:

| name | type | units | meaning |
|---|---|---|---|
| `x, y, z` | float | as declared in `coordinates.unit` | energy-deposition position, in the module-local frame, axis order and offset as declared in `coordinates` (see below) |
| `time` | float | ns | global time of the energy deposition |
| `n_photons` | int | n/a | number of photons of this hit, already sampled by the actor (and reduced by the efficiency map, if any); always ≥ 1 |

A model that was never trained on timing information is allowed to ignore `time` internally, but the function signature must still accept it, the actor always passes five arguments.

With `input_mode: "vector"` the model gets one entry per photon:

| name | type | units | meaning |
|---|---|---|---|
| `x, y, z` | 1-D float array | as declared in `coordinates.unit` | one entry per photon, the position of the hit this photon belongs to |
| `time` | 1-D float array | ns | one entry per photon, the global time of that hit |

All four arrays have the same length, which is the batch size, so a separate `n_photons` is not passed. Output row `i` has to belong to input entry `i`, since that is how the actor assigns each photon back to its hit. For the same reason a vector-mode model has to return exactly one row per entry it was given and cannot drop photons.

The actor collects photons and calls the model with exactly `target_batch` of them, so one call usually covers several hits and, since the pool is not emptied per event, several events. A hit can be split across two calls. Only the last call of a run is smaller. If another digitizer reads the actor's output, the actor's `event_wise_pooled` has to be set: the pool is then emptied at the end of every event, so that digitizer gets all photons of an event within that event.

Pooling is what makes the batches large enough to use a GPU well. Measured on an RTX 5080 with an NSF model, the cost per photon stops dropping above roughly 50000 photons per call, while a typical hit produces a few thousand. Calling the model once per hit therefore spends about half the time on per-call overhead.

### Outputs

The model returns multiple one-dimensional arrays, each 1-D sequence should be in a form such that `np.asarray(..., dtype=np.float64)` can consume without error. An array represents a specific quantity (e.g., detected X location), and one row represents one optical photon. The output that GATE produces and how it interacts with the model is defined in the manifest's `outputs` list. The number of `outputs` entries that are model columns, i.e. that declare neither a constant `value` nor `derived`, must equal the number of columns the model returns.

The output digi collection carries the declared attributes under their GATE names (so a `PostPositionLocalModule` entry appears as the branches `PostPositionLocalModule_X/_Y/_Z`), plus `SourceHitIndex`, a number that identifies the hit each photon came from, unique across events and threads. `skip_attributes=["SourceHitIndex"]` leaves it out, e.g. when `EventID` (as a `"from_hit"` output) is enough to group the photons.

### Reproducibility

The hits, the photon counts and the efficiency draws come from Geant4's generator, so they follow the GATE seed for every format. The noise a model draws inside its graph (e.g. `RandomNormalLike`) does not. For an ONNX bundle the actor therefore seeds onnxruntime from the GATE seed (`sim.random_seed`, or the seed drawn for `"auto"`) before it builds the session, and a second run with the same seed gives the same photons, bit for bit. TorchScript bundles are not seeded.

This only holds for:
- the same hardware, execution provider and onnxruntime version. CPU and CUDA give different photons for the same seed.
- the same batches. Pooled and event-wise pooled cut the photons into different calls and so give different photons, as does another `target_batch`.
- one thread. With several threads the workers call the model in a different order every run. That works, but is not reproducible.

onnxruntime has one generator per process. Each actor derives its own seed from the GATE seed and its name, so two actors get different noise, and a renamed actor gets other noise. On CUDA, all actors draw from the one generator in the order of their calls, which is fixed with one thread. The seed is set once per simulation, so the noise continues across runs. Every split job has its own GATE seed and so its own noise.

A random node with its own `seed` attribute keeps that seed, so every GATE seed would get the same noise. Export the model without one.

## Bundle Layout

A bundle is either a directory or a zip file containing a manifest and the serialized model it describes.
```
my_bundle/
  manifest.json
  model.onnx          # or model.pt (TorchScript)
  efficiency.npz      # optional, see "Efficiency Map"
```

`GenerativeModelBundle` opens the directory or zip file and reads `manifest.json` from the root. The entry `model_file` in the manifest declares the model file that should be used.

### manifest.json
This is an example.
```json
{
  "schema_version": 3,
  "format": "onnx",
  "model_file": "model.onnx",

  "outputs": [
    {"attribute": "PostPositionLocalModule", "component": "x", "unit": "mm", "offset": 0.0},
    {"attribute": "PostPositionLocalModule", "component": "y", "unit": "mm", "offset": 0.0},
    {"attribute": "Direction",               "component": "x", "unit": "1"},
    {"attribute": "Direction",               "component": "y", "unit": "1"},
    {"attribute": "Direction",               "component": "z", "unit": "1"},
    {"attribute": "KineticEnergy", "unit": "eV"},
    {"attribute": "GlobalTime",    "unit": "ns", "semantics": "relative_to_hit"},

    {"attribute": "PostPositionLocalModule", "component": "z", "unit": "mm", "value": -5.0}
  ],

  "coordinates": {
    "axes_order": ["depth", "transverse", "axial"],
    "offset": [0.0, 0.0, -5.0],
    "unit": "mm"
  },
  "training": {"crystal_size_mm": [3.0, 3.0, 10.0], "material": "BGO", "module_configuration":"3x3"},

  "batch": {"input_mode": "vector", "target_batch": 50000},

  "efficiency": {"file": "efficiency.npz", "interpolation": ["nearest", "linear", "nearest"]}
}
```

**`schema_version`**: The current version is `3`.

**`format`**: Needs to be either `"torchscript"` or `"onnx"`. It selects which loader is used. Attention: Only models shipped as ONNX have been tested extensively so far.

**`model_file`**: Path to the model file, relative to the bundle root.

**`outputs`**: Defines which quantities the model/actor produces. There might be additional quantities that are not directly generated by the model but derived from other outputs of the model. In general the model output might be a subset of the outputs defined here.

**`coordinates`**: Defines the interpretation of the position axes.
- `axes_order`: Declares the permutation of `["depth", "transverse", "axial"]`. The actor reads GATE's module-local frame (`PostPositionLocalModule`) as `(x=depth, y=transverse, z=axial)`, so the module has to be built with these axes. If your model was trained with a different ordering, declare it (`["transverse", "axial", "depth"]`) and the actor will permute GATE's coordinates into that order before calling your model. `axes_order` describes only the input side, it has no effect on `outputs`.
- `offset`: Origin offset in the model's own axis order and in `unit`, each meaning *the value added to that coordinate so that (0,0,0) lies at the module center*. A model whose depth axis starts at the sensor surface of a 10 mm deep module declares `-5.0` on its depth axis (or `-0.5` with `unit: "cm"`).
- `unit`: The length unit the model expects its input coordinates in, as a name from `opengate.g4_units`. The actor converts the positions into this unit before calling the model.

**`training`**: Descriptive metadata of the model that is being used. This is probably the first thing to cross check if the model's output doesn't match with prior physics expectation.

**`batch`**:
- `input_mode`: Either `"scalar"` or `"vector"`, see the Inputs section. Required. `"vector"` is what allows the actor to pool photons from several hits into one call, which is the faster option; `"scalar"` keeps one call per hit.
- `target_batch`: The number of photons per model call.
  - Scalar mode: the maximum number of samples per call. A bigger hit is split into several calls. `null` or left out means one call per hit, whatever its size.
  - Vector mode: the exact number of samples per call. `null` or left out means 50000.

  Use it to keep a call within the GPU memory. Smaller calls cost more time, since each call carries its own overhead.

**`efficiency`**: Optional, see below.

### Efficiency Map

The map gives the efficiency for points (x, y, z) in the module: the probability that a photon released there reaches the sensor. x, y and z are in the model's coordinates, like the inputs (`axes_order`, `offset`, `unit`).

`efficiency.npz` stores the x, y and z values of the grid as three arrays, named as in `axes_order`, and the efficiencies in `efficiency`, where `efficiency[i, j, k]` belongs to the point (x[i], y[j], z[k]).

Between the points, `interpolation` decides per axis: `"linear"` or `"nearest"`. Outside the grid the edge value is used. For a crystal array, use one point per crystal center with `"nearest"`, so the efficiency stays constant inside each crystal.

### The Outputs List
`outputs` declares the columns being used. **The order of the list is the order in which the model returns its columns**, so no second mapping table is needed. Names and types are checked against `GateDigiAttributeManager` itself, not against a list maintained in OpenGATE, so the schema cannot go stale when GATE gains new attributes.

| field | required | meaning |
|---|---|---|
| `attribute` | yes | name of a GATE digi attribute |
| `unit` | yes | unit in which the model delivers this quantity |
| `component` | only for 3-vectors | `"x"`, `"y"` or `"z"` |
| `offset` | no | added to the value, in the same unit as the quantity; see `coordinates.offset` for the sign convention |
| `value` | no | a fixed value instead of a model column, see below |
| `semantics` | no | currently only needed for time: `"absolute"` (default) or `"relative_to_hit"` |
| `derived` | no | `"world_from_module"` or `"from_hit"`: the actor computes or copies this one itself, see below |

#### Units

Each attribute needs to have a unit. The unit names are those of `opengate.g4_units`, the scaling is performed by the actor so that the model can stay in the units it was trained on. Attributes without a unit should get the unit `1`. `offset` and `value` are given in the same unit as the quantity itself.

#### Constant Attributes

A model might not generate all the attributes needed, e.g., it generates only the x- and y-component (since the z-component is not of interest). To complete the 3-vector without the model having to generate constant values, there is the option to declare such an attribute with the `value` keyword.
Attributes marked with `value` are not a model column and are not considered for the list order corresponding to the model's output order. Offsets are not applied to those attributes.

#### Semantics

This field currently only applies to the time attribute and declares whether the generated timestamps are returned as sum of the initial hit timestamp and model's generated values (`relative_to_hit`), or if the return is only the model's generated values (`absolute`).

#### Derived outputs (`derived`)

Some outputs are needed, which are not directly generated by the model. Those attributes are marked with the `derived` keyword and take no `unit`, `component`, `value` or `offset`. The current version has two derivations defined.

##### `"world_from_module"`

A model works in the module-local frame, so it cannot produce a world-frame position. Instead the actor can provide this information, by inverting the very transform GATE used to make `PostPositionLocalModule` in the first place.

```json
{"attribute": "PostPosition", "derived": "world_from_module"}
```

Two requirements are needed:

- `PostPositionLocalModule` must itself be declared and complete in the same manifest. There is nothing to transform otherwise.
- The **input** digi collection must carry `PreStepUniqueVolumeID`, which is what stores the navigation history the transform is read from:

  ```python
  hc.attributes = [..., "PreStepUniqueVolumeID"]
  ```

  The actor requires it only when a manifest actually declares a derived output, so manifests that do not are unaffected.

##### `"from_hit"`

The optical output carries no unique identity of its own (e.g., which module was hit). Every module writes into the same `PostPositionLocalModule` range, so without help the only way back to the module a photon came from is a join on the hits tree via `SourceHitIndex`. A `"from_hit"` entry copies an attribute of the source hit onto each of its photons:

```json
{"attribute": "PreStepUniqueVolumeID", "derived": "from_hit"}
{"attribute": "EventID", "derived": "from_hit"}
```

The attribute must be present on the **input** digi collection:

```python
hc.attributes = [..., "PreStepUniqueVolumeID", "EventID"]
```