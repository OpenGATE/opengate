import io
import json
import zipfile
from pathlib import Path

import numpy as np

from opengate.exception import fatal, warning
from opengate.utility import g4_units

SUPPORTED_SCHEMA_VERSION = 3
SUPPORTED_FORMATS = ("torchscript", "onnx")

# How the model takes its conditioning. 'scalar': one position per call plus a
# carrier array whose length sets the batch size. 'vector': one conditioning
# entry per photon, so a single call can cover photons from several hits,
# which is what lets the actor fill the batches.
INPUT_MODE_SCALAR = "scalar"
INPUT_MODE_VECTOR = "vector"
SUPPORTED_INPUT_MODES = (INPUT_MODE_SCALAR, INPUT_MODE_VECTOR)

# photons per call in vector mode when the manifest does not state a
# target_batch, see docs/generative_bundle_contract.md
DEFAULT_TARGET_BATCH = 50000

# The axes of PostPositionLocalModule as the actor reads them: the module is
# built with x along the depth (radial), y transverse and z axial, as in
# og_actor161_pet_sim_setup.py.
GATE_LOCAL_AXES = ("depth", "transverse", "axial")

# unit name for dimensionless quantities (factor 1), not a g4_units name
DIMENSIONLESS_UNIT = "1"

VECTOR_COMPONENTS = ("x", "y", "z")

# The world coordinates are not an output of the model, so they are derived
# from an existing output.
MODULE_LOCAL_ATTRIBUTE = "PostPositionLocalModule"
DERIVED_WORLD_FROM_MODULE = "world_from_module"

DERIVED_FROM_HIT = "from_hit"
FROM_HIT_ATTRIBUTES = ("PreStepUniqueVolumeID", "EventID")

SUPPORTED_DERIVATIONS = (DERIVED_WORLD_FROM_MODULE, DERIVED_FROM_HIT)

# how the efficiency map is read between its grid points, per axis
SUPPORTED_INTERPOLATIONS = ("nearest", "linear")


def unit_factor(unit, what, owner):
    """
    The factor that converts a value given in 'unit' into GATE's internal
    units. '1' means dimensionless; every other name must be one g4_units
    knows. owner starts every error message, e.g. "Generative model bundle
    '<path>'".
    """
    if unit is None:
        fatal(f"{owner}: {what} does not declare a 'unit'.")
    if unit == DIMENSIONLESS_UNIT:
        return 1.0
    if unit not in g4_units:
        fatal(
            f"{owner}: {what} declares "
            f"unit={unit!r}, which is not a unit GATE knows. Use a name from "
            f"opengate.g4_units (e.g. 'mm', 'ns', 'eV', 'MeV'), or "
            f"'{DIMENSIONLESS_UNIT}' for a dimensionless quantity."
        )
    return float(g4_units[unit])


class GenerativeModelBundle:
    """
    Loads a generative-model bundle (directory or zip) conforming to
    docs/generative_bundle_contract.md and exposes generate_batch() (scalar
    mode) and generate_pooled() (vector mode), so it can be used directly as
    the 'generator' of a DigitizerOpticalGenerativeActor.
    """

    def __init__(self, bundle_path, defer_model_load=False):
        """
        The manifest is read and checked here. With defer_model_load=True the
        model itself is not loaded yet (no torch/onnxruntime import, no GPU
        session), so a bundle can be checked early and the loading cost only
        comes when the simulation starts. Call load_model() before generating.
        """
        self.bundle_path = Path(bundle_path)
        self._zip = None
        self.manifest = self._load_manifest()
        self._validate_manifest()
        self.format = self.manifest["format"]
        self.coordinates = self.manifest["coordinates"]
        self.outputs = validate_outputs(
            self.manifest["outputs"], f"Generative model bundle '{self.bundle_path}'"
        )
        # small, so it is read and checked here even when the model is deferred
        self.efficiency = self._load_efficiency()
        self._model = None if defer_model_load else self._load_model()

    def load_model(self, seed=None):
        """
        Deserialize the model if it was not loaded in __init__. Idempotent.

        seed: ONNX only, seeds onnxruntime for the noise drawn in the graph.
        The session is then always built again, since its CPU kernels read
        the seed when they are built. Other formats ignore it.
        """
        if seed is not None and self.format == "onnx":
            self._model = self._load_onnx_model(seed)
        elif self._model is None:
            self._model = self._load_model()

    def close(self):
        if self._zip is not None:
            self._zip.close()
            self._zip = None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    # the loaded model and an open zip cannot be pickled, e.g. when a run in
    # its own process sends the actors back. load_model() loads it again.
    def __getstate__(self):
        state = self.__dict__.copy()
        state["_model"] = None
        state["_zip"] = self._zip is not None
        return state

    def __setstate__(self, state):
        reopen_zip = state.pop("_zip")
        self.__dict__.update(state)
        self._zip = zipfile.ZipFile(self.bundle_path) if reopen_zip else None

    # -- manifest -----------------------------------------------------

    def _load_manifest(self):
        if self.bundle_path.is_dir():
            manifest_path = self.bundle_path / "manifest.json"
            if not manifest_path.exists():
                fatal(
                    f"Generative model bundle '{self.bundle_path}' is missing "
                    f"manifest.json."
                )
            with open(manifest_path) as f:
                return json.load(f)
        elif zipfile.is_zipfile(self.bundle_path):
            self._zip = zipfile.ZipFile(self.bundle_path)
            if "manifest.json" not in self._zip.namelist():
                fatal(
                    f"Generative model bundle '{self.bundle_path}' is missing "
                    f"manifest.json."
                )
            with self._zip.open("manifest.json") as f:
                return json.load(f)
        else:
            fatal(
                f"Generative model bundle path '{self.bundle_path}' is neither "
                f"a directory nor a zip file."
            )

    def _validate_manifest(self):
        schema_version = self.manifest.get("schema_version")
        if schema_version != SUPPORTED_SCHEMA_VERSION:
            fatal(
                f"Generative model bundle '{self.bundle_path}' has "
                f"schema_version={schema_version!r}, but only "
                f"schema_version={SUPPORTED_SCHEMA_VERSION} is supported."
            )
        fmt = self.manifest.get("format")
        if fmt not in SUPPORTED_FORMATS:
            fatal(
                f"Generative model bundle '{self.bundle_path}' declares "
                f"format={fmt!r}, which is not one of {SUPPORTED_FORMATS}."
            )
        if "model_file" not in self.manifest:
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest is "
                f"missing required field 'model_file'."
            )
        for required_section in ("coordinates", "training", "batch", "outputs"):
            if required_section not in self.manifest:
                fatal(
                    f"Generative model bundle '{self.bundle_path}' manifest is "
                    f"missing required section '{required_section}'."
                )
        axes_order = self.manifest["coordinates"].get("axes_order")
        if sorted(axes_order or []) != ["axial", "depth", "transverse"]:
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest has "
                f"invalid coordinates.axes_order={axes_order!r}; expected a "
                f"permutation of ['depth', 'transverse', 'axial']."
            )
        unit_factor(
            self.manifest["coordinates"].get("unit"),
            "coordinates",
            f"Generative model bundle '{self.bundle_path}'",
        )
        offset = self.manifest["coordinates"].get("offset", [0.0, 0.0, 0.0])
        if len(offset) != 3:
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest has "
                f"coordinates.offset={offset!r}; expected three numbers, one "
                f"per axis, in the model's own axis order."
            )
        input_mode = self.manifest["batch"].get("input_mode")
        if input_mode not in SUPPORTED_INPUT_MODES:
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest has "
                f"batch.input_mode={input_mode!r}, which is not one of "
                f"{SUPPORTED_INPUT_MODES}."
            )
        target_batch = self.manifest["batch"].get("target_batch")
        if target_batch is not None and (
            not isinstance(target_batch, int)
            or isinstance(target_batch, bool)
            or target_batch < 1
        ):
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest has "
                f"batch.target_batch={target_batch!r}; expected a positive "
                f"whole number, or null for the default."
            )

    def _load_efficiency(self):
        """
        The optional efficiency map in the model's coordinates, or None.
        A dict with the axes, the values and the interpolation per axis.
        """
        entry = self.manifest.get("efficiency")
        if entry is None:
            return None
        where = f"Generative model bundle '{self.bundle_path}': efficiency"
        if not isinstance(entry, dict) or "file" not in entry:
            fatal(f"{where} must be a dict with at least a 'file'.")
        interpolation = entry.get("interpolation")
        if (
            not isinstance(interpolation, list)
            or len(interpolation) != 3
            or any(i not in SUPPORTED_INTERPOLATIONS for i in interpolation)
        ):
            fatal(
                f"{where}.interpolation={interpolation!r}; expected one of "
                f"{SUPPORTED_INTERPOLATIONS} per axis, in the order of "
                f"coordinates.axes_order."
            )

        # a bundle may come from elsewhere, so no pickled objects
        data = np.load(
            io.BytesIO(self._read_bundle_bytes(entry["file"], "efficiency.file")),
            allow_pickle=False,
        )
        axes_order = self.coordinates["axes_order"]
        missing = [k for k in (*axes_order, "efficiency") if k not in data.files]
        if missing:
            fatal(
                f"{where} file '{entry['file']}' lacks the arrays {missing}; it "
                f"needs one array per axis named as in coordinates.axes_order, "
                f"plus 'efficiency'."
            )
        axes = []
        for name in axes_order:
            axis = np.asarray(data[name], dtype=np.float64)
            if (
                axis.ndim != 1
                or len(axis) == 0
                or not np.all(np.isfinite(axis))
                or np.any(np.diff(axis) <= 0)
            ):
                fatal(
                    f"{where}: the axis '{name}' must be a 1-D array of strictly "
                    f"increasing numbers."
                )
            axes.append(axis)
        values = np.asarray(data["efficiency"], dtype=np.float64)
        if values.shape != tuple(len(a) for a in axes):
            fatal(
                f"{where}: 'efficiency' has shape {values.shape}, but its axes "
                f"{axes_order} have {[len(a) for a in axes]} values."
            )
        if not np.all(np.isfinite(values)) or values.min() < 0 or values.max() > 1:
            fatal(f"{where}: every value must be a probability between 0 and 1.")
        return {"axes": axes, "values": values, "interpolation": interpolation}

    @property
    def input_mode(self):
        """
        'scalar' - one position per call, the batch size carried separately.
        'vector' - one conditioning entry per photon, so one call can cover
        photons from several hits.
        """
        return self.manifest["batch"]["input_mode"]

    @property
    def target_batch(self):
        """
        Scalar mode: the maximum number of samples per call.
        Vector mode: the exact number of samples per call.
        """
        return self.manifest["batch"].get("target_batch")

    # -- model loading --------------------------------------------------

    def _read_model_bytes(self):
        return self._read_bundle_bytes(self.manifest["model_file"], "model_file")

    def _read_bundle_bytes(self, name, field):
        if self._zip is not None:
            return self._zip.read(name)
        path = self.bundle_path / name
        if not path.exists():
            fatal(
                f"Generative model bundle '{self.bundle_path}' manifest "
                f"declares {field}='{name}', but that file does not exist."
            )
        return path.read_bytes()

    def _load_model(self):
        fmt = self.format
        if fmt == "torchscript":
            return self._load_torchscript_model()
        if fmt == "onnx":
            return self._load_onnx_model()
        fatal(f"Unknown generative model bundle format '{fmt}'.")

    def _load_torchscript_model(self):
        try:
            import torch
        except ImportError:
            fatal(
                f"Generative model bundle '{self.bundle_path}' requires torch "
                f"(format='torchscript'), but torch is not installed."
            )

        device = "cuda" if torch.cuda.is_available() else "cpu"
        if device == "cpu":
            warning(
                f"Generative model bundle '{self.bundle_path}' is running on the "
                f"CPU: torch.cuda.is_available() is False."
            )
        buffer = io.BytesIO(self._read_model_bytes())
        model = torch.jit.load(buffer, map_location=device)
        model.eval()
        return model

    def _load_onnx_model(self, seed=None):
        try:
            import onnxruntime
        except ImportError:
            fatal(
                f"Generative model bundle '{self.bundle_path}' requires "
                f"onnxruntime (format='onnx'), but onnxruntime is not "
                f"installed."
            )
        # global for the process; must come before the session is built
        if seed is not None:
            onnxruntime.set_seed(seed)
        requested = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        session = onnxruntime.InferenceSession(
            self._read_model_bytes(), providers=requested
        )

        # If onnxruntime falls back to the CPU:
        if "CUDAExecutionProvider" not in session.get_providers():
            available = onnxruntime.get_available_providers()
            if "CUDAExecutionProvider" in available:
                hint = (
                    "onnxruntime ships the CUDA provider but could not load it, "
                    "which usually means its CUDA/cuDNN libraries are not on the "
                    "loader path. If torch is installed with CUDA support, they "
                    "are typically already in site-packages, e.g.:\n"
                    "  export LD_LIBRARY_PATH="
                    "$(python -c 'import site;print(site.getsitepackages()[0])')"
                    "/nvidia/cu13/lib:$LD_LIBRARY_PATH\n"
                    "Check the onnxruntime log lines above for the exact "
                    "library it failed to open."
                )
            else:
                hint = "this onnxruntime build has no CUDA provider."
            warning(
                f"Generative model bundle '{self.bundle_path}' is running on the "
                f"CPU: {hint}"
            )
        return session

    # -- coordinate convention ------------------------------------------

    def expected_local_axes_order(self):
        """
        The order in which the model expects GATE's local axes, as indices into
        (x, y, z) of PostPositionLocalModule, from coordinates.axes_order.
        """
        axes_order = self.coordinates["axes_order"]
        return [GATE_LOCAL_AXES.index(name) for name in axes_order]

    def coordinate_unit_factor(self):
        """How many GATE length units (mm) one unit of coordinates.unit is."""
        return unit_factor(
            self.coordinates.get("unit"),
            "coordinates",
            f"Generative model bundle '{self.bundle_path}'",
        )

    def expected_local_position_offset(self):
        """
        The offset in mm, in the model's own axis order, that is added to the
        interaction position before it is handed to the model. It is minus
        coordinates.offset, which is what has to be added to a model coordinate
        to put (0, 0, 0) at the module iso-center.
        """
        factor = self.coordinate_unit_factor()
        offset = self.coordinates.get("offset", [0.0, 0.0, 0.0])
        return [-v * factor for v in offset]

    # -- output schema ----------------------------------------------------

    def resolved_outputs(self):
        """The validated output schema, see validate_outputs()."""
        return self.outputs

    # -- inference --------------------------------------------------------

    def _require_model(self, what):
        if self._model is None:
            fatal(
                f"Generative model bundle '{self.bundle_path}' was created with "
                f"defer_model_load=True and its model has not been loaded yet. "
                f"Call load_model() before {what}()."
            )

    def generate_batch(self, x, y, z, time, n_photons):
        """
        Returns one 1-D array per declared model column, in manifest order.
        All of them share one length, which may be smaller than n_photons if
        the model drops photons that never reach the sensor.
        """
        self._require_model("generate_batch")
        if self.input_mode != INPUT_MODE_SCALAR:
            fatal(
                f"Generative model bundle '{self.bundle_path}' declares "
                f"batch.input_mode={self.input_mode!r}; generate_batch() takes "
                f"one position per call and only applies to "
                f"input_mode={INPUT_MODE_SCALAR!r}. Use generate_pooled()."
            )
        if self.format == "torchscript":
            return self._generate_batch_torch(x, y, z, time, n_photons)
        if self.format == "onnx":
            return self._generate_batch_onnx(x, y, z, time, n_photons)
        fatal(f"Unknown generative model bundle format '{self.format}'.")

    def generate_pooled(self, x, y, z, time):
        """
        The vector-mode counterpart of generate_batch: every argument is a 1-D
        array with one entry per photon, so one call can carry photons from
        several hits. All four must have the same length.

        Returns one 1-D array per declared model column, in manifest order,
        with entry i belonging to input entry i.
        """
        self._require_model("generate_pooled")
        if self.input_mode != INPUT_MODE_VECTOR:
            fatal(
                f"Generative model bundle '{self.bundle_path}' declares "
                f"batch.input_mode={self.input_mode!r}; generate_pooled() needs "
                f"one conditioning entry per photon and only applies to "
                f"input_mode={INPUT_MODE_VECTOR!r}. Use generate_batch()."
            )
        lengths = {len(x), len(y), len(z), len(time)}
        if len(lengths) != 1:
            fatal(
                f"Generative model bundle '{self.bundle_path}': generate_pooled "
                f"was given conditioning arrays of differing lengths "
                f"({sorted(lengths)}). All four must have one entry per photon."
            )
        if self.format == "torchscript":
            return self._generate_pooled_torch(x, y, z, time)
        if self.format == "onnx":
            return self._generate_pooled_onnx(x, y, z, time)
        fatal(f"Unknown generative model bundle format '{self.format}'.")

    def _generate_batch_torch(self, x, y, z, time, n_photons):
        import torch

        with torch.no_grad():
            output = self._model(
                float(x), float(y), float(z), float(time), int(n_photons)
            )
        return tuple(np.asarray(t.cpu().numpy(), dtype=np.float64) for t in output)

    def _generate_batch_onnx(self, x, y, z, time, n_photons):
        feeds = {
            "x": np.array(x, dtype=np.float32),
            "y": np.array(y, dtype=np.float32),
            "z": np.array(z, dtype=np.float32),
            "time": np.array(time, dtype=np.float32),
            "n_photons_carrier": np.zeros(n_photons, dtype=np.int64),
        }
        outputs = self._model.run(None, feeds)
        return tuple(np.asarray(o, dtype=np.float64) for o in outputs)

    def _generate_pooled_torch(self, x, y, z, time):
        import torch

        with torch.no_grad():
            output = self._model(
                torch.as_tensor(x, dtype=torch.float32),
                torch.as_tensor(y, dtype=torch.float32),
                torch.as_tensor(z, dtype=torch.float32),
                torch.as_tensor(time, dtype=torch.float32),
            )
        return tuple(np.asarray(t.cpu().numpy(), dtype=np.float64) for t in output)

    def _generate_pooled_onnx(self, x, y, z, time):
        # onnxruntime rejects anything but float32 here, and all four arrays
        # must share one length (checked by the caller).
        feeds = {
            "x": np.ascontiguousarray(x, dtype=np.float32),
            "y": np.ascontiguousarray(y, dtype=np.float32),
            "z": np.ascontiguousarray(z, dtype=np.float32),
            "time": np.ascontiguousarray(time, dtype=np.float32),
        }
        outputs = self._model.run(None, feeds)
        return tuple(np.asarray(o, dtype=np.float64) for o in outputs)


def validate_outputs(outputs, owner):
    """
    Checks an 'outputs' list against GATE's digi attributes and returns one
    resolved dict per entry (column index, constant, unit factor, offset).
    owner names the bundle or the actor at the start of every error message.
    """
    import opengate_core as g4

    if not isinstance(outputs, (list, tuple)) or len(outputs) == 0:
        fatal(
            f"{owner}: 'outputs' must be a "
            f"non-empty list of declared output attributes."
        )

    manager = g4.GateDigiAttributeManager.GetInstance()
    available = set(manager.GetAvailableDigiAttributeNames())

    resolved = []
    seen_components = {}  # attribute name -> set of components already declared
    column_index = 0

    for i, entry in enumerate(outputs):
        where = f"outputs[{i}]"
        attribute = entry.get("attribute")
        if attribute is None:
            fatal(f"{owner}: {where} is missing the required field 'attribute'.")
        if attribute not in available:
            fatal(
                f"{owner}: {where} declares "
                f"attribute={attribute!r}, which is not a GATE digi attribute. "
                f"See GateDigiAttributeManager for the available names."
            )

        att_type = manager.GetDigiAttributeByName(attribute).GetDigiAttributeType()
        derived = entry.get("derived")
        # A from_hit value is copied from the input hit, not produced by the
        # model, so it is not restricted to the model's floating point types.
        allowed_types = (
            ("D", "3", "U", "I") if derived == DERIVED_FROM_HIT else ("D", "3")
        )
        if att_type not in allowed_types:
            if derived == DERIVED_FROM_HIT:
                why = (
                    f"Only {list(FROM_HIT_ATTRIBUTES)} can be carried over from "
                    f"the hit that produced the photon."
                )
            else:
                why = (
                    "A generative model produces floating point numbers, so only "
                    "attributes of type 'D' (double) and '3' (3-vector) can be "
                    "filled from a model output."
                )
            fatal(
                f"{owner}: {where} declares "
                f"attribute={attribute!r}, whose type is '{att_type}'. {why}"
            )

        # A derived output is computed by the actor from another declared
        # attribute, therefore no model column, no component and no unit.
        if derived is not None:
            if derived not in SUPPORTED_DERIVATIONS:
                fatal(
                    f"{owner}: {where} declares "
                    f"derived={derived!r}, which is not a derivation this "
                    f"version knows. Supported: {list(SUPPORTED_DERIVATIONS)}."
                )
            for forbidden in ("value", "offset", "component", "unit"):
                if forbidden in entry:
                    fatal(
                        f"{owner}: {where} "
                        f"declares both 'derived' and {forbidden!r}. A derived "
                        f"output is computed by the actor from another "
                        f"attribute, so it takes no {forbidden}."
                    )
            if derived == DERIVED_WORLD_FROM_MODULE and att_type != "3":
                fatal(
                    f"{owner}: {where} declares "
                    f"derived={derived!r} on attribute {attribute!r}, whose "
                    f"type is '{att_type}'. A derived position must be a "
                    f"3-vector attribute."
                )
            if derived == DERIVED_FROM_HIT and attribute not in FROM_HIT_ATTRIBUTES:
                fatal(
                    f"{owner}: {where} declares "
                    f"derived={DERIVED_FROM_HIT!r} on attribute {attribute!r}. "
                    f"Only {list(FROM_HIT_ATTRIBUTES)} can be carried over from "
                    f"the hit that produced the photon."
                )
            if attribute in seen_components:
                fatal(
                    f"{owner}: {where} declares "
                    f"attribute {attribute!r} a second time. Each output can be "
                    f"filled only once."
                )
            # world_from_module fills all three components at once; a from_hit
            # attribute is a scalar and must not claim components it has not.
            seen_components[attribute] = (
                set(VECTOR_COMPONENTS) if att_type == "3" else {""}
            )
            resolved.append(
                {
                    "attribute": attribute,
                    "component": None,
                    "relative_to_hit": False,
                    "derived": derived,
                    "column_index": -1,
                    "constant": 0.0,
                    "factor": 1.0,
                    "offset": 0.0,
                }
            )
            continue

        component = entry.get("component")
        if att_type == "3":
            if component not in VECTOR_COMPONENTS:
                fatal(
                    f"{owner}: {where} declares "
                    f"the 3-vector attribute {attribute!r} but "
                    f"component={component!r}; expected one of "
                    f"{list(VECTOR_COMPONENTS)}."
                )
        elif component is not None:
            fatal(
                f"{owner}: {where} declares "
                f"component={component!r} for {attribute!r}, which is a scalar "
                f"attribute, not a 3-vector."
            )

        declared = seen_components.setdefault(attribute, set())
        key = component if att_type == "3" else ""
        if key in declared:
            label = (
                f"component {component!r} of {attribute!r}"
                if att_type == "3"
                else f"attribute {attribute!r}"
            )
            fatal(
                f"{owner}: {where} declares "
                f"{label} a second time. Each output can be filled only once."
            )
        declared.add(key)

        has_value = "value" in entry
        has_offset = "offset" in entry
        if has_value and has_offset:
            fatal(
                f"{owner}: {where} declares "
                f"both 'value' and 'offset'. A constant is already given in "
                f"the GATE frame, so no offset applies to it."
            )

        semantics = entry.get("semantics", "absolute")
        if semantics not in ("absolute", "relative_to_hit"):
            fatal(
                f"{owner}: {where} declares "
                f"semantics={semantics!r}; expected 'absolute' or "
                f"'relative_to_hit'."
            )
        if semantics == "relative_to_hit" and "Time" not in attribute:
            fatal(
                f"{owner}: {where} declares "
                f"semantics='relative_to_hit' on attribute {attribute!r}, "
                f"which is not a time. Only a time can be a delay relative to "
                f"the hit."
            )

        factor = unit_factor(entry.get("unit"), where, owner)

        resolved_entry = {
            "attribute": attribute,
            "component": component if att_type == "3" else None,
            "relative_to_hit": semantics == "relative_to_hit",
            "derived": None,
        }
        if has_value:
            # a constant is given directly in the GATE frame, no offset applies
            resolved_entry["column_index"] = -1
            resolved_entry["constant"] = float(entry["value"]) * factor
            resolved_entry["factor"] = 1.0
            resolved_entry["offset"] = 0.0
        else:
            resolved_entry["column_index"] = column_index
            resolved_entry["constant"] = 0.0
            resolved_entry["factor"] = factor
            resolved_entry["offset"] = float(entry.get("offset", 0.0)) * factor
            column_index += 1
        resolved.append(resolved_entry)

    if column_index == 0:
        fatal(
            f"{owner}: every entry in 'outputs' "
            f"declares a constant 'value', so no model column is read at all. "
            f"A bundle whose outputs are all constants does not need a model."
        )

    # C++ writes a 3-vector as a whole, so all three components are needed
    for attribute, declared in seen_components.items():
        att_type = manager.GetDigiAttributeByName(attribute).GetDigiAttributeType()
        if att_type == "3" and declared != set(VECTOR_COMPONENTS):
            missing = sorted(set(VECTOR_COMPONENTS) - declared)
            fatal(
                f"{owner}: the 3-vector "
                f"attribute {attribute!r} is missing the component(s) "
                f"{missing}. All three must be defined either by a model column "
                f"or by a constant 'value'."
            )

    # a world-frame position is computed from the module-local one, so that
    # attribute has to be in the schema and complete (the loop above already
    # guarantees completeness for whatever is present)
    if any(e["derived"] == DERIVED_WORLD_FROM_MODULE for e in resolved):
        if MODULE_LOCAL_ATTRIBUTE not in seen_components:
            fatal(
                f"{owner}: an output declares "
                f"derived={DERIVED_WORLD_FROM_MODULE!r}, which is computed from "
                f"{MODULE_LOCAL_ATTRIBUTE!r}, but that attribute is not part of "
                f"the outputs. Declare its three components as well."
            )

    return resolved
