from typing import List
import numpy as np
from scipy.spatial.transform import Rotation
import opengate_core as g4
from ..base import process_cls
from .base import ActorBase
from ..exception import fatal, warning
from ..definitions import fwhm_to_sigma
from ..utility import g4_units
from ..image import (
    align_image_with_physical_volume,
    update_image_py_to_cpp,
    get_py_image_from_cpp_image,
)
from .actoroutput import ActorOutputRoot, ActorOutputRunStackedImage


def ene_win_peak(name, energy, energy_width_percent):
    energy_width_percent = energy * energy_width_percent / 2
    e_min = energy - energy_width_percent
    e_max = energy + energy_width_percent
    a = {"name": name, "min": e_min, "max": e_max}
    return a


def ene_win_down_scatter(name, peak_min_value, energy_width_percent):
    e_max = peak_min_value
    e_min = e_max / (1 + energy_width_percent / 2)
    a = {"name": name, "min": e_min, "max": e_max}
    return a


def ene_win_up_scatter(name, peak_max_value, energy_width_percent):
    e_min = peak_max_value
    e_max = e_min / (1 - energy_width_percent / 2)
    a = {"name": name, "min": e_min, "max": e_max}
    return a


def energy_windows_peak_scatter(
    peak_name,
    down_scatter_name,
    up_scatter_name,
    peak,
    peak_width,
    down_scatter_width,
    up_scatter_width=None,
):
    if up_scatter_width is None:
        up_scatter_width = down_scatter_width
    p = ene_win_peak(peak_name, peak, peak_width)
    do = ene_win_down_scatter(down_scatter_name, p["min"], down_scatter_width)
    up = ene_win_up_scatter(up_scatter_name, p["max"], up_scatter_width)
    return do, p, up


def get_simplified_digitizer_channels_Tc99m(spect_name, scatter_flag):
    keV = g4_units.keV
    # Tc99m
    channels = [
        {"name": f"scatter_{spect_name}", "min": 114 * keV, "max": 126 * keV},
        {"name": f"peak140_{spect_name}", "min": 126 * keV, "max": 154 * keV},
    ]
    if not scatter_flag:
        channels.pop(0)
    return channels


def get_simplified_digitizer_channels_Lu177(spect_name, scatter_flag):
    # Lu177, Ljungberg2016
    keV = g4_units.keV
    channels = [
        {"name": f"scatter1_{spect_name}", "min": 96 * keV, "max": 104 * keV},
        {"name": f"peak113_{spect_name}", "min": 104 * keV, "max": 121.48 * keV},
        {"name": f"scatter2_{spect_name}", "min": 122.48 * keV, "max": 133.12 * keV},
        {"name": f"scatter3_{spect_name}", "min": 176.46 * keV, "max": 191.36 * keV},
        {"name": f"peak208_{spect_name}", "min": 192.36 * keV, "max": 223.6 * keV},
    ]
    if not scatter_flag:
        channels.pop(0)
        channels.pop(1)
        channels.pop(1)
    return channels


def get_simplified_digitizer_channels_In111(spect_name, scatter_flag):
    # In111
    keV = g4_units.keV
    channels = [
        {"name": f"scatter1_{spect_name}", "min": 150 * keV, "max": 156 * keV},
        {"name": f"peak171_{spect_name}", "min": 156 * keV, "max": 186 * keV},
        {"name": f"scatter2_{spect_name}", "min": 186 * keV, "max": 192 * keV},
        {"name": f"scatter3_{spect_name}", "min": 218 * keV, "max": 224 * keV},
        {"name": f"peak245_{spect_name}", "min": 224 * keV, "max": 272 * keV},
    ]
    if not scatter_flag:
        channels.pop(0)
        channels.pop(1)
        channels.pop(1)
    return channels


def get_simplified_digitizer_channels_I131(spect_name, scatter_flag):
    # I131
    keV = g4_units.keV
    channels = [
        {"name": f"scatter1_{spect_name}", "min": 314 * keV, "max": 336 * keV},
        {"name": f"peak364_{spect_name}", "min": 336 * keV, "max": 392 * keV},
        {"name": f"scatter2_{spect_name}", "min": 392 * keV, "max": 414 * keV},
        {"name": f"scatter3_{spect_name}", "min": 414 * keV, "max": 556 * keV},
        {"name": f"scatter4_{spect_name}", "min": 556 * keV, "max": 595 * keV},
        {"name": f"peak637_{spect_name}", "min": 595 * keV, "max": 679 * keV},
    ]
    if not scatter_flag:
        channels.pop(0)
        channels.pop(1)
        channels.pop(1)
        channels.pop(1)
    return channels


def get_simplified_digitizer_channels_rad(spect_name, rad, scatter_flag):
    available_rad = {
        "Tc99m": get_simplified_digitizer_channels_Tc99m,
        "Lu177": get_simplified_digitizer_channels_Lu177,
        "In111": get_simplified_digitizer_channels_In111,
        "I131": get_simplified_digitizer_channels_I131,
    }

    if rad not in available_rad:
        fatal(
            f"Error, the radionuclide {rad} is not known, list of available is: {available_rad}"
        )

    return available_rad[rad](spect_name, scatter_flag)


class Digitizer:
    """
    Simple helper class to reduce the code size when creating a digitizer.
    It only avoids repeating attached_to, output and input_digi_collection parameters.
    """

    def __init__(self, sim, volume_name, digit_name):
        # input param
        self.simulation = sim
        self.volume_name = volume_name
        self.name = digit_name
        # store
        self.actors = []

        # start by the hit collection
        self.hc = self.set_hit_collection()

    def __str__(self):
        s = ""
        for a in self.actors:
            s += a.name + " "
        return s

    def set_hit_collection(self):
        hc = self.simulation.add_actor(
            "DigitizerHitsCollectionActor", f"{self.name}_hits"
        )
        hc.attached_to = self.volume_name
        hc.output_filename = ""
        hc.attributes = [
            "PostPosition",
            "TotalEnergyDeposit",
            "PreStepUniqueVolumeID",
            "PostStepUniqueVolumeID",
            "GlobalTime",
        ]
        self.actors.append(hc)
        return hc

    def add_module(self, module_type, module_name=None):
        index = len(self.actors)
        if module_name is None:
            module_name = f"{self.name}_{index}"
        mod = self.simulation.add_actor(module_type, module_name)
        mod.attached_to = self.actors[index - 1].attached_to
        if "input_digi_collection" in mod.user_info:
            mod.input_digi_collection = self.actors[index - 1].name
        first_key = next(iter(mod.user_output))
        # ``mod.user_output[...]`` returns the raw ActorOutput object, not the
        # user-facing interface proxy. Disabling persistence must therefore go
        # through the explicit setter method so the internal item config is
        # updated, instead of creating a stray Python attribute named
        # ``write_to_disk`` on the ActorOutput instance.
        mod.user_output[first_key].set_write_to_disk(False)
        self.actors.append(mod)
        return mod

    def get_last_module(self):
        return self.actors[-1]

    def find_module(self, s):
        """
        Find the first module that contains the s string
        """
        for m in self.actors:
            if s == m.name:
                return m
        # if not found, find the closest
        for m in self.actors:
            if s in m.name:
                return m
        return None

    def find_module_by_type(self, module_type):
        for m in self.actors:
            if m.type_name == module_type:
                return m
        fatal(
            f'Error, the module type "{module_type}" is not found in the digitizer "{self.name}"'
        )
        return None


attribute_policy_names = ("max", "min", "first", "last", "energy_winner")


def check_volume_name_option(actor, option_name):
    """Check that the option (group_volume, discretize_volume) is one existing
    volume name. Only the depth of this volume in the volume tree is used."""
    name = actor.user_info[option_name]
    if name is None:
        return
    if not isinstance(name, str):
        fatal(
            f"Error in the actor '{actor.name}': the option {option_name} must be "
            f"the name of one volume, not {name}. Only the depth of this volume in "
            f"the volume tree is used, so one name is enough for all the volumes "
            f"at the same depth."
        )
    actor.simulation.volume_manager.get_volume(name)


def check_attribute_policies(actor, computed_attributes=()):
    """
    Check the option attribute_policies of a digitizer that groups digi
    (adder, readout, charge induction): known policies, no policy for the
    attributes computed by the module or skipped. The types of the
    attributes are checked on the C++ side (GateDigiAttributePolicies).
    """
    for att_name, att_policy in actor.attribute_policies.items():
        if att_policy not in attribute_policy_names:
            fatal(
                f"Actor '{actor.name}': unknown policy '{att_policy}' for the attribute "
                f"'{att_name}'. Available policies: {attribute_policy_names}"
            )
        if att_name in actor.skip_attributes:
            fatal(
                f"Actor '{actor.name}': the attribute '{att_name}' has a policy "
                f"but is in skip_attributes."
            )
        if att_name in computed_attributes:
            fatal(
                f"Actor '{actor.name}': no attribute policy can be set for '{att_name}', "
                f"this attribute is computed by the module."
            )


class DigitizerBase(ActorBase):
    _output_name_root = "root_output"

    # hints for IDE
    authorize_repeated_volumes: bool

    user_info_defaults = {
        "authorize_repeated_volumes": (
            False,
            {
                "doc": "User must say explicitly that the digitizer can work with repeated volumes",
            },
        ),
    }

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(self, *args, **kwargs)

    # def _add_user_output_root(self, **kwargs):
    #     """Specialized method to add a root user output in digitizers.
    #     The output name is hard-coded at the class-level and the same for all digitizers,
    #     i.e. in all digitizers, the user can do:
    #     digitizer.user_output.root_output
    #     Additionally, the C++ classes expect an output with this name.
    #     """
    #
    #     if self._output_name_root in self.user_output:
    #         fatal(
    #             f"The actor '{self.name}' already has a user_output called '{self._output_name_root}'."
    #             f"Probably, the method _add_user_output_root() was called more than once, "
    #             f"while it can be used only to add a single root output as in most digitizers. "
    #         )
    #     return self._add_user_output(ActorOutputRoot, self._output_name_root, **kwargs)

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        if self.authorize_repeated_volumes is True:
            return
        att = self.attached_to
        if not isinstance(self.attached_to, (list, tuple)):
            att = [self.attached_to]
        for a in att:
            current = self.simulation.volume_manager.get_volume(a).parent
            while (
                current is not None
                and current.name != "world"
                and hasattr(current, "g4_transform")
            ):
                if len(current.g4_transform) > 1:
                    fatal(
                        f"This digitizer actor name '{self.name}' is attached to the volume '{self.attached_to}'. "
                        f"However, this volume is a daughter of the repeated volume '{current.name}'. It means it will "
                        f"gather data from all repeated instances. If you are "
                        f"sure, enable the option 'authorize_repeated_volumes'."
                    )
                current = current.parent

    def initialize(self):
        ActorBase.initialize(self)

    def finalize_simulation(self):
        """Finalize digitizer outputs on the Python side."""
        super().finalize_simulation()

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in finalize_simulation().
        pass


class DigitizerWithRootOutput(DigitizerBase):

    user_output_config = {
        "root_output": {
            "actor_output_class": ActorOutputRoot,
        },
    }


class DigitizerAdderActor(DigitizerWithRootOutput, g4.GateDigitizerAdderActor):
    """Equivalent to Gate "adder": gather all hits of an event in the same volume.
    Input: a HitsCollection, need aat least TotalEnergyDeposit and PostPosition attributes
    Output: a Single collections

    Policies:
    - EnergyWinnerPosition: consider position and energy of the hit with the max energy for all other attributes (Time, etc.): the value of the winner is used.
    - EnergyWeightedCentroidPosition: computed the energy-weighted centroid position for all other attributes (Time, etc.): the value the last seen hit is used.
    """

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "Attributes to be considered. ",
            },
        ),
        "output": (
            "singles.root",
            {
                "deprecated": "Use output_filename instead. ",
            },
        ),
        "input_digi_collection": (
            "Hits",
            {
                "doc": "Digi collection to be used as input. ",
            },
        ),
        "policy": (
            "EnergyWinnerPosition",
            {
                "doc": "Digi collection to be used as input. ",
                "allowed_values": (
                    "EnergyWeightedCentroidPosition",
                    "EnergyWinnerPosition",
                ),
            },
        ),
        "time_difference": (
            False,
            {
                "doc": "FIXME",
            },
        ),
        "number_of_hits": (
            False,
            {
                "doc": "FIXME",
            },
        ),
        "group_by_attribute": (
            "",
            {
                "doc": "Name of an int attribute of the input digi (empty: none). The digi of "
                "an event are also grouped by its value: with the SplitCopyIDAttribute, "
                "the copies of a splitting (e.g. VolumeEntrySplittingActor) are added "
                "separately, as separate histories.",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "FIXME",
            },
        ),
        "group_volume": (
            None,
            {
                "doc": "Name of a volume: the hits are grouped by the volume (copy) at the "
                "same depth in the volume tree as this one, i.e. by the volume, among "
                "the hit volume and its mothers, at this depth. Only the depth is used: "
                "one name covers all the volumes at the same depth. If not set, the hits "
                "are grouped by the volume (copy) in which they are.",
            },
        ),
        "attribute_policies": (
            {},
            {
                "doc": "Dictionary {attribute name: policy} to choose, for some attributes, "
                "which hit gives its value to the single (the default is described above). "
                "Policies: 'max' or 'min' (hit with the largest/smallest value, numeric attributes only), "
                "'first' or 'last' (earliest/latest hit according to GlobalTime), "
                "'energy_winner' (hit with the largest energy deposit). ",
            },
        ),
    }

    attribute_policy_names = attribute_policy_names

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerAdderActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        if (
            self.policy != "EnergyWinnerPosition"
            and self.policy != "EnergyWeightedCentroidPosition"
        ):
            fatal(
                f"Error, the policy for the Adder '{self.name}' must be EnergyWinnerPosition or "
                f"EnergyWeightedCentroidPosition, while is is '{self.policy}'"
            )
        check_volume_name_option(self, "group_volume")
        check_attribute_policies(
            self, ("TotalEnergyDeposit", "PostPosition", "GlobalTime")
        )

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def set_group_by_depth(self):
        # FIXME: this helper is duplicated across multiple digitizer classes.
        # Refactor the group_volume-to-depth translation into a shared base
        # implementation once the digitizer hierarchy is cleaned up.
        depth = -1
        if self.user_info.group_volume is not None:
            depth = self.simulation.volume_manager.get_volume(
                self.user_info.group_volume
            ).volume_depth_in_tree
        self.SetGroupVolumeDepth(depth)

    def StartSimulationAction(self):
        self.set_group_by_depth()
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerAdderActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerAdderActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerBlurringActor(DigitizerWithRootOutput, g4.GateDigitizerBlurringActor):
    """
    Digitizer module for blurring an attribute (single value only, not a vector).
    Usually for energy or time.
    """

    user_info_defaults = {
        "input_digi_collection": (
            "Hits",
            {
                "doc": "Digi collection to be used as input. ",
            },
        ),
        "blur_attribute": (
            None,
            {
                "doc": "FIXME",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "FIXME",
            },
        ),
        "blur_method": (
            "Gaussian",
            {
                "doc": "FIXME",
                "allowed_values": (
                    "Gaussian",
                    "InverseSquare",
                    "Linear",
                ),
            },
        ),
        "blur_sigma": (
            None,
            {
                "doc": "FIXME",
            },
        ),
        "blur_reference_value": (
            0,
            {
                "doc": "FIXME",
            },
        ),
        "blur_resolution": (
            0,
            {
                "doc": "FIXME",
            },
        ),
        "blur_slope": (
            0,
            {
                "doc": "FIXME",
            },
        ),
    }

    type_name = "DigitizerBlurringActor"

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerBlurringActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    @property
    def blur_fwhm(self):
        return self.blur_sigma / fwhm_to_sigma

    @blur_fwhm.setter
    def blur_fwhm(self, value):
        self.blur_sigma = value * fwhm_to_sigma

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        self.initialize_blurring_parameters()

    def initialize(self):
        # group_volume existence is validated during resolve_and_validate_config();
        # runtime preparation here only translates it into the depth expected by C++.
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def initialize_blurring_parameters(self):
        if self.blur_method == "Gaussian":
            self.set_param_gauss()
        if self.blur_method == "InverseSquare":
            self.set_param_inverse_square()
        if self.blur_method == "Linear":
            self.set_param_linear()

    def set_param_gauss(self):
        if self.blur_sigma is None:
            fatal(f"Error, use blur_sigma or blur_fwhm")
        self.blur_reference_value = -1
        self.blur_resolution = -1
        self.blur_slope = 0

    def set_param_inverse_square(self):
        if self.blur_reference_value < 0 or self.blur_reference_value is None:
            fatal(
                f"Error, use positive blur_reference_value "
                f"(current value =  {self.blur_reference_value}"
            )
        if self.blur_resolution < 0 or self.blur_resolution is None:
            fatal(
                f"Error, use positive blur_resolution "
                f"(current value =  {self.blur_resolution}"
            )
        self.blur_sigma = -1
        if self.blur_slope is None:
            self.blur_slope = 0

    def set_param_linear(self):
        self.set_param_inverse_square()
        if self.blur_slope is None:
            fatal(
                f"Error, use positive blur_slope "
                f"(current value =  {self.blur_slope}"
            )

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerBlurringActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerBlurringActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerDeadTimeActor(DigitizerWithRootOutput, g4.GateDigitizerDeadTimeActor):
    """
    Dititizer module for simulating dead time
    (drops singles that occur briefly after a previous one, in the same volume).
    """

    user_info_defaults = {
        "input_digi_collection": (
            "Singles",
            {
                "doc": "Digi collection to be used as input.",
            },
        ),
        "dead_time": (
            0,
            {
                "doc": "Time interval after one digi during which following digis are dropped",
            },
        ),
        "policy": (
            "NonParalyzable",
            {
                "doc": "Policy controlling whether the dead time interval is extended when new digis occur. "
                + "NonParalyzable: the dead time interval is fixed and does not change when new digis occur during that interval. "
                + "Paralyzable: when a new digi arrives during the current dead time interval, the interval is extended to last until dead_time after the new digi. ",
                "allowed_values": (
                    "NonParalyzable",
                    "Paralyzable",
                ),
            },
        ),
        "group_volume": (
            None,
            {
                "doc": "Name of the volume in which the dead time effect takes place",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "The memory consumed by the actor is minimized after having processed the specified amount of digis",
            },
        ),
        "sorting_time": (
            1e3,
            {
                "doc": "Time interval during which digis are buffered for time-sorting",
            },
        ),
        "thread_sync_enabled": (
            True,
            {
                "doc": "Thread synchronization is applied to limit sorting buffer size",
            },
        ),
        "sorting_buffer_size": (
            5e4,
            {
                "doc": "Sorting buffer size (digis) at which thread synchronization is applied",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "Attributes to be omitted from the output.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerDeadTimeActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        check_volume_name_option(self, "group_volume")

    def initialize(self):
        # group_volume existence is validated during resolve_and_validate_config();
        # runtime preparation here only translates it into the depth expected by C++.
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def set_group_by_depth(self):
        # FIXME: this helper is duplicated across multiple digitizer classes.
        # Refactor the group_volume-to-depth translation into a shared base
        # implementation once the digitizer hierarchy is cleaned up.
        depth = -1
        if self.user_info.group_volume is not None:
            depth = self.simulation.volume_manager.get_volume(
                self.user_info.group_volume
            ).volume_depth_in_tree
        self.SetGroupVolumeDepth(depth)

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        self.set_group_by_depth()
        g4.GateDigitizerDeadTimeActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerDeadTimeActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerPileupActor(DigitizerWithRootOutput, g4.GateDigitizerPileupActor):
    """
    Dititizer module for simulating pile-up
    (combining singles that occur close to each other in time, in the same volume).
    """

    user_info_defaults = {
        "input_digi_collection": (
            "Singles",
            {
                "doc": "Digi collection to be used as input.",
            },
        ),
        "time_window": (
            0,
            {
                "doc": "Time window during which consecutive digis are merged into a single digi",
            },
        ),
        "time_window_policy": (
            "NonParalyzable",
            {
                "doc": "Policy controlling how the pileup window is updated when new digis occur. "
                + "NonParalyzable: the time window is fixed and does not change when new digis occur. "
                + "Paralyzable: the time window is extended each time a new digi occurs within the current time window. "
                + "EnergyWinnerParalyzable: the time window is extended when a new digi occurs within the current time window, "
                + "if this digi has a higher energy than the previous digis in the current window.",
                "allowed_values": (
                    "NonParalyzable",
                    "Paralyzable",
                    "EnergyWinnerParalyzable",
                ),
            },
        ),
        "position_attribute_policy": (
            "EnergyWeightedCentroid",
            {
                "doc": "Policy used to determine the PostPosition attribute of the piled-up digi. "
                + "EnergyWinner: the position of the digi with the highest energy is used. "
                + "EnergyWeightedCentroid: the position is the energy-weighted centroid of all piled-up digis.",
                "allowed_values": ("EnergyWinner", "EnergyWeightedCentroid"),
            },
        ),
        "attribute_policy": (
            "First",
            {
                "doc": "Policy used to determine the value of all attributes of the piled-up digi other than TotalEnergyDeposit and PostPosition. "
                + "First: the attribute value of the first digi is used. "
                + "EnergyWinner: the attribute value of the digi with the highest energy is used. "
                + "Last: the attribute value of the last digi is used.",
                "allowed_values": ("First", "EnergyWinner", "Last"),
            },
        ),
        "group_volume": (
            None,
            {
                "doc": "Name of the volume in which digis are piled up.",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "The memory consumed by the actor is minimized after having processed the specified amount of digis",
            },
        ),
        "sorting_time": (
            1e3,
            {
                "doc": "Time interval during which digis are buffered for time-sorting",
            },
        ),
        "thread_sync_enabled": (
            True,
            {
                "doc": "Thread synchronization is applied to limit sorting buffer size",
            },
        ),
        "sorting_buffer_size": (
            5e4,
            {
                "doc": "Sorting buffer size (digis) at which thread synchronization is applied",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "Attributes to be omitted from the output.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerPileupActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        check_volume_name_option(self, "group_volume")

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def set_group_by_depth(self):
        # FIXME: this helper is duplicated across multiple digitizer classes.
        # Refactor the group_volume-to-depth translation into a shared base
        # implementation once the digitizer hierarchy is cleaned up.
        depth = -1
        if self.user_info.group_volume is not None:
            depth = self.simulation.volume_manager.get_volume(
                self.user_info.group_volume
            ).volume_depth_in_tree
        self.SetGroupVolumeDepth(depth)

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        self.set_group_by_depth()
        g4.GateDigitizerPileupActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerPileupActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerSpatialBlurringActor(
    DigitizerWithRootOutput, g4.GateDigitizerSpatialBlurringActor
):
    """
    Digitizer module for blurring a (global) spatial position.
    """

    # hints for IDE
    attributes: List
    input_digi_collection: str
    skip_attributes: List
    clear_every: int
    blur_attribute: str
    blur_sigma: float
    edge_policy: str
    limits_volume: str
    keep_in_solid_limits: bool
    use_truncated_Gaussian: bool

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "Attributes to be considered. ",
            },
        ),
        "input_digi_collection": (
            "Hits",
            {
                "doc": "FIXME",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "clear_every": (
            int(1e5),
            {
                "doc": "FIXME",
            },
        ),
        "blur_attribute": (
            None,
            {
                "doc": "Which attribute to blur, e.g. PostPosition.",
            },
        ),
        "blur_sigma": (
            None,
            {
                "doc": "std. dev. for the blurring.",
            },
        ),
        "edge_policy": (
            None,
            {
                "doc": "What to do near the limits of the 'limits_volume' (its bounding box): "
                "'none': plain Gaussian, the position may end up outside the volume; "
                "'clamp': the positions outside are moved onto the boundary; "
                "'truncated': truncated Gaussian (same sigma, the position is drawn again "
                "inside the limits; near an edge, the blurred positions are closer to the "
                "true one, by less than sigma on average); "
                "'truncated_std': truncated Gaussian whose width is increased near the "
                "edges so that the rms distance between the blurred and the true position "
                "stays equal to sigma (when possible). "
                "Default (None) is 'truncated', unless one of the former options "
                "keep_in_solid_limits or use_truncated_Gaussian is set.",
                "allowed_values": (None, "none", "clamp", "truncated", "truncated_std"),
            },
        ),
        "limits_volume": (
            None,
            {
                "doc": "Name of the volume that defines the coordinate system of the blurring "
                "and the limits used by edge_policy. Default (None): the volume the actor "
                "is attached to (e.g. the whole crystal block, even if it is made of "
                "pixels). Can be a volume inside it (e.g. the crystal pixel) to keep the "
                "blurred position in the volume where the digi is.",
            },
        ),
        "keep_in_solid_limits": (
            None,
            {
                "doc": "Former option, use edge_policy instead. "
                "True (and use_truncated_Gaussian False) is edge_policy='clamp'; "
                "False (and use_truncated_Gaussian False) is edge_policy='none'.",
            },
        ),
        "use_truncated_Gaussian": (
            None,
            {
                "doc": "Former option, use edge_policy instead. "
                "True is edge_policy='truncated_std' (the rms distance is kept equal to sigma).",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        # base classes
        ActorBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerSpatialBlurringActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    @property
    def blur_fwhm(self):
        return self.blur_sigma / fwhm_to_sigma

    @blur_fwhm.setter
    def blur_fwhm(self, value):
        if not hasattr(value, "__len__"):
            value = [value] * 3
        self.blur_sigma = np.array(value) * fwhm_to_sigma

    def initialize_blurring_parameters(self):
        if self.blur_sigma is None:
            fatal(f"Error in the actor '{self.name}': use blur_sigma or blur_fwhm")
        if not hasattr(self.blur_sigma, "__len__"):
            self.blur_sigma = [self.blur_sigma] * 3

    def get_edge_policy(self):
        """The edge policy, taking into account the two former options."""
        keep = self.keep_in_solid_limits
        trunc = self.use_truncated_Gaussian
        if keep is None and trunc is None:
            return "truncated" if self.edge_policy is None else self.edge_policy
        if self.edge_policy is not None:
            fatal(
                f"Error in the actor '{self.name}': use edge_policy only, not with "
                f"the former options keep_in_solid_limits or use_truncated_Gaussian."
            )
        # former behaviour: both options were True by default, and the truncated
        # Gaussian was applied whatever keep_in_solid_limits
        if trunc is None or trunc:
            return "truncated_std"
        if keep is None or keep:
            return "clamp"
        return "none"

    def get_limits_volume(self):
        """The name of the volume that defines the limits (default: attached_to)."""
        v = self.limits_volume
        if v is None:
            v = self.attached_to
            if not isinstance(v, str):
                fatal(
                    f"Error in the actor '{self.name}': it is attached to several "
                    f"volumes ({v}), set limits_volume."
                )
        elif not isinstance(v, str):
            v = v.name
        if v not in self.simulation.volume_manager.volumes:
            fatal(
                f"Error in the actor '{self.name}': the limits_volume '{v}' is not "
                f"a volume of the simulation."
            )
        return v

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        self.initialize_blurring_parameters()
        self.get_edge_policy()
        self.get_limits_volume()

    def initialize(self):
        DigitizerBase.initialize(self)
        # the C++ side receives the resolved values (the user values are kept)
        user_info = self.user_info.copy()
        user_info["edge_policy"] = self.get_edge_policy()
        user_info["limits_volume"] = self.get_limits_volume()
        self.InitializeUserInfo(user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerSpatialBlurringActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerSpatialBlurringActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerEfficiencyActor(
    DigitizerWithRootOutput, g4.GateDigitizerEfficiencyActor
):
    """
    Digitizer module for simulating efficiency.
    """

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "Attributes to be considered. ",
            },
        ),
        "input_digi_collection": (
            "Hits",
            {
                "doc": "FIXME",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "FIXME",
            },
        ),
        "efficiency": (
            1.0,
            {
                "doc": "FIXME",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        # base classes
        ActorBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerEfficiencyActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def initialize_blurring_parameters(self):
        if not (0.0 <= self.efficiency <= 1.0):
            self.warn_user(
                f"Efficency set to {self.efficiency}, which is not in [0;1]."
            )

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        self.initialize_blurring_parameters()

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerEfficiencyActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerEfficiencyActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerEnergyWindowsActor(
    DigitizerWithRootOutput, g4.GateDigitizerEnergyWindowsActor
):
    """
    Consider a list of hits and arrange them according to energy intervals.
    Input: one DigiCollection
    Output: as many DigiCollections as the number of energy windows
    """

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "Attributes to be considered. ",
            },
        ),
        "input_digi_collection": (
            "Hits",
            {
                "doc": "FIXME",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "FIXME",
            },
        ),
        "channels": (
            [],
            {
                "doc": "FIXME",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerEnergyWindowsActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerEnergyWindowsActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerEnergyWindowsActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerHitsCollectionActor(
    DigitizerWithRootOutput, g4.GateDigitizerHitsCollectionActor
):
    """
    Build a list of hits in a given volume.
    - the list of attributes to be stored is given in the 'attributes' options
    - output as root
    """

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "Attributes to be considered. ",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "FIXME",
            },
        ),
        "debug": (
            False,
            {
                "doc": "FIXME",
            },
        ),
        "keep_zero_edep": (
            False,
            {
                "doc": "By default, only the steps with a non-zero energy deposit "
                "create a hit. Set to True to keep all the steps (e.g. the photon "
                "interactions without energy deposit, or the Transportation steps). "
                "Note that some steps with ProcessDefinedStep = Transportation "
                "(step limited by a volume boundary) have a non-zero energy "
                "deposit: the energy lost by a charged particle along the step. "
                "They are real deposits and are kept; some of them can be very "
                "small (e.g. 1e-20 keV).",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerHitsCollectionActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GateDigitizerHitsCollectionActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerHitsCollectionActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerProjectionActor(DigitizerBase, g4.GateDigitizerProjectionActor):
    """
    This actor takes as input HitsCollections and performed binning in 2D images.
    If there are several HitsCollection as input, the slices will correspond to each HC.
    If there are several runs, images will also be slice-stacked.
    """

    # hints for IDE
    input_digi_collections: List[str]
    spacing: List[float]
    size: List[int]
    physical_volume_index: int
    origin_as_image_center: bool
    detector_orientation_matrix: np.ndarray

    user_info_defaults = {
        # FIXME: implement a setter hook so the user can provide digitizer instances instead of their name,
        # like in attached_to
        "input_digi_collections": (
            ["Hits"],
            {
                "doc": "FIXME",
            },
        ),
        "spacing": (
            [4 * g4_units.mm, 4 * g4_units.mm],
            {"doc": "spacing of the 2D projection (pixel size)"},
        ),
        "size": (
            [128, 128],
            {"doc": "size of the 2D projection in pixels"},
        ),
        "physical_volume_index": (
            -1,
            {
                "doc": "When attached to a repeated volume, this option indicate which copy is used",
            },
        ),
        "origin_as_image_center": (
            True,
            {
                "doc": "If True, the origin of the output image is set such that "
                "the center of the image is at (0,0). Otherwise, the origin is "
                "the one of the image attached to the volume.",
            },
        ),
        "detector_orientation_matrix": (
            Rotation.from_euler("x", 0).as_matrix(),
            {
                "doc": "Rotation matrix (3x3) of the projection image with respect "
                "to the volume it is attached to. By default (identity), the "
                "projection plane is the XY plane of the volume, and the "
                "positions are projected along its Z axis. With a rotation R, the "
                "image axes are R.x and R.y, and the projection is along R.z, e.g. "
                "Rotation.from_euler('y', 90, degrees=True).as_matrix() for a "
                "detector whose thickness is along X (image axes: -Z and Y).",
            },
        ),
    }

    # all runs are stacked in the same image (slices of run r: channels of run r)
    user_output_config = {
        "counts": {
            "actor_output_class": ActorOutputRunStackedImage,
        },
        "squared_counts": {
            "actor_output_class": ActorOutputRunStackedImage,
            "active": False,
        },
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output(ActorOutputSingleImage, "projection")
        self.start_output_origin = None
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerProjectionActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        # for the moment, we cannot use this actor with several volumes
        m = self.attached_to
        if hasattr(m, "__len__") and not isinstance(m, str):
            fatal(
                f"Sorry, cannot (yet) use several attached_to volumes for "
                f"DigitizerProjectionActor {self.user_info.name}"
            )
        if self.authorize_repeated_volumes is True:
            fatal(
                f"Sorry, cannot (yet) use ProjectionActor with repeated volumes, "
                f"set 'authorize_repeated_volumes' to False"
            )

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    @property
    def output_size(self):
        # consider 3D images, third dimension can be the energy windows
        output_size = list(self.size)
        if len(output_size) != 2:
            fatal(
                f"Error, the size must be a 2-vector (2D) while it is {output_size}. "
                f"Note: The size along the third dimension is automatically set to 1."
            )
        output_size.append(1)
        return output_size

    @property
    def output_spacing(self):
        # consider 3D images, the third dimension can be the energy windows
        output_spacing = list(self.spacing)
        if len(output_spacing) != 2:
            fatal(
                f"Error, the spacing must be a 2-vector (2D) while it is {output_spacing}. "
                f"Note: The spacing along the third dimension is automatically set to 1."
            )
        output_spacing.append(1)
        return output_spacing

    def compute_thickness(self, volume, channels):
        """
        Get the thickness of the detector volume, in the correct direction.
        By default, it is Z. We use the 'projection_orientation' to get the correct one.
        """
        vol = self.actor_engine.simulation_engine.volume_engine.get_volume(volume)
        if len(vol.g4_physical_volumes) < 1:
            fatal(
                f"The actor {self.name} is attached to '{self.attached_to}' which has "
                f"no associated g4_physical_volumes (probably a parameterized volume?) and cannot "
                f"be used. Try to attach it to the mother volume of the parameterized volume."
            )

        solid = vol.g4_physical_volumes[0].GetLogicalVolume().GetSolid()
        pMin = g4.G4ThreeVector()
        pMax = g4.G4ThreeVector()
        solid.BoundingLimits(pMin, pMax)
        d = np.array([0, 0, 1.0])
        d = np.dot(self.detector_orientation_matrix, d)
        imax = np.argmax(np.abs(d))
        thickness = (pMax[imax] - pMin[imax]) / channels
        return thickness

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        # for the moment, we cannot use this actor with several volumes
        if hasattr(self.attached_to, "__len__") and not isinstance(
            self.attached_to, str
        ):
            fatal(
                f"Sorry, cannot (yet) use several mothers volumes for "
                f"DigitizerProjectionActor {self.name}"
            )

        # define the new size and spacing according to the nb of channels
        # and according to the volume shape
        size = self.output_size
        spacing = self.output_spacing
        size[2] = len(self.input_digi_collections) * len(
            self.simulation.run_timing_intervals
        )
        spacing[2] = self.compute_thickness(self.attached_to, size[2])

        # we use the image associated with run 0 for the entire simulation
        # in the future, this actor should implement a BeginOfRunActionMasterThread
        # to be able to work on a per-run basis
        self.user_output.counts.create_empty_image(0, size, spacing)

        # check physical_volume_index and number of repeating
        n = len(self.attached_to_volume.g4_physical_volumes)
        if n > 1:
            if self.physical_volume_index >= n or self.physical_volume_index < 0:
                fatal(
                    f"The actor '{self.name}' is attached to '{self.attached_to}' which is repeated {n} times. "
                    f"You must set a valid 'physical_volume_index' between O to {n-1} while "
                    f"it is {self.physical_volume_index}."
                )
        else:
            # force the index to be zero
            self.physical_volume_index = 0

        # initial position (will be anyway updated in BeginOfRunSimulation)
        try:
            pv = self.attached_to_volume.g4_physical_volumes[self.physical_volume_index]
        except KeyError:
            fatal(
                f"Error in the DigitizerProjectionActor {self.name}. "
                f"No physical volume found for index {self.physical_volume_index} "
                f"in volume {self.attached_to_volume.name}"
            )
            pv = None  # avoid warning from IDE
        align_image_with_physical_volume(
            self.attached_to_volume, self.user_output.counts.data_per_run[0].image
        )
        self.SetPhysicalVolumeName(str(pv.GetName()))

        # update the cpp image and start
        update_image_py_to_cpp(
            self.user_output.counts.data_per_run[0].image, self.fImage, True
        )

        # uncertainty ?
        if self.user_output.squared_counts.get_active():
            self.user_output.squared_counts.create_empty_image(0, size, spacing)
            align_image_with_physical_volume(
                self.attached_to_volume,
                self.user_output.squared_counts.data_per_run[0].image,
            )
            update_image_py_to_cpp(
                self.user_output.squared_counts.data_per_run[0].image,
                self.fSquaredImage,
                True,
            )
            self.EnableSquaredImage(True)

        # keep the initial origin
        self.start_output_origin = list(
            self.user_output.counts.data_per_run[0].get_image_properties().origin
        )
        g4.GateDigitizerProjectionActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in finalize_simulation().
        g4.GateDigitizerProjectionActor.EndSimulationAction(self)

    def finalize_simulation(self):
        """Transfer the projection image from C++ to Python and finalize outputs."""

        # retrieve the image
        self.user_output.counts.store_data(
            "merged", get_py_image_from_cpp_image(self.fImage)
        )

        # set its properties
        info = self.user_output.counts.data_per_run[0].get_image_properties()
        spacing = info.spacing
        if self.origin_as_image_center:
            origin = -info.size * spacing / 2.0 + spacing / 2.0
        else:
            origin = self.start_output_origin
        origin[2] = 0
        spacing[2] = 1
        self.user_output.counts.merged_data.image.SetSpacing(list(spacing))
        self.user_output.counts.merged_data.image.SetOrigin(list(origin))

        # FIXME: DigitizerProjectionActor currently uses ``data_per_run[0]`` as
        # temporary internal scaffolding for image properties/runtime setup and
        # later moves the actual result into ``merged_data`` before deleting
        # the run-0 slot. This works pragmatically but blurs the actor-output
        # semantics: per-run slots should represent true user-facing per-run
        # output, not internal scratch state. Revisit this actor so temporary
        # runtime bookkeeping is structurally separate from actual output slots.
        #
        # Related concern: this method still writes certain outputs explicitly
        # instead of relying purely on the generic actor-output finalization
        # path below, which suggests the projection actor does not yet align
        # cleanly with the standard actor-output workflow.
        # remove the image for run 0 as the result is in merged_data
        self.user_output.counts.data_per_run.pop(0)
        self.user_output.counts.write_data_if_requested(which="merged")

        # squared ?
        if self.user_output.squared_counts.get_active():
            self.user_output.squared_counts.store_data(
                "merged", get_py_image_from_cpp_image(self.fSquaredImage)
            )
            self.user_output.squared_counts.merged_data.image.SetSpacing(list(spacing))
            self.user_output.squared_counts.merged_data.image.SetOrigin(list(origin))
            self.user_output.squared_counts.data_per_run.pop(0)
            self.user_output.squared_counts.write_data_if_requested(which="merged")

        DigitizerBase.finalize_simulation(self)


class CoincidenceSorterActor(DigitizerWithRootOutput, g4.GateCoincidenceSorterActor):
    """
    Module for detecting coincident singles in different volumes.
    """

    user_info_defaults = {
        "input_digi_collection": (
            "Singles",
            {
                "doc": "Digi collection to be used as input.",
            },
        ),
        "window": (
            0,
            {
                "doc": "Coincidence window, maximum time difference between singles to be paired as a coincidence.",
            },
        ),
        "offset": (
            0,
            {
                "doc": "Offset of the coincidence window, for estimating the number of random coincidences.",
            },
        ),
        "multiples_policy": (
            "TakeAllGoods",
            {
                "doc": "Rule to apply when multiple coincidences occur in the same coincidence window",
                "allowed_values": (
                    "RemoveMultiples",
                    "TakeAllGoods",
                    "TakeWinnerOfGoods",
                    "TakeIfOnlyOneGood",
                    "TakeWinnerIfIsGood",
                    "TakeWinnerIfAllAreGoods",
                ),
            },
        ),
        "multi_window": (
            True,
            {
                "doc": "True if every single opens its own coincidence window, False if only one coincidence window can be open at a time.",
            },
        ),
        "min_transaxial_distance": (
            None,
            {
                "doc": "Minimally required transaxial distance between singles to be considered a valid coincidence.",
            },
        ),
        "max_axial_distance": (
            None,
            {
                "doc": "Maximally allowed axial distance between singles to be considered a valid coincidence.",
            },
        ),
        "transaxial_plane": (
            "XY",
            {
                "doc": "Transaxial plane.",
                "allowed_values": ("XY", "YZ", "XZ"),
            },
        ),
        "group_volume": (
            None,
            {
                "doc": "Name of the volume in which coincidences are detected.",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "The memory consumed by the actor is minimized after having processed the specified amount of digis",
            },
        ),
        "sorting_time": (
            1e3,
            {
                "doc": "Time interval during which digis are buffered for time-sorting",
            },
        ),
        "thread_sync_enabled": (
            True,
            {
                "doc": "Thread synchronization is applied to limit sorting buffer size",
            },
        ),
        "sorting_buffer_size": (
            5e4,
            {
                "doc": "Sorting buffer size (digis) at which thread synchronization is applied",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "Attributes to be omitted from the output.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateCoincidenceSorterActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        check_volume_name_option(self, "group_volume")

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def set_group_by_depth(self):
        # FIXME: this helper is duplicated across multiple digitizer classes.
        # Refactor the group_volume-to-depth translation into a shared base
        # implementation once the digitizer hierarchy is cleaned up.
        depth = -1
        if self.user_info.group_volume is not None:
            depth = self.simulation.volume_manager.get_volume(
                self.user_info.group_volume
            ).volume_depth_in_tree
        self.SetGroupVolumeDepth(depth)

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        self.set_group_by_depth()
        g4.GateCoincidenceSorterActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateCoincidenceSorterActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class DigitizerReadoutActor(DigitizerAdderActor, g4.GateDigitizerReadoutActor):
    """
    This actor is a DigitizerAdderActor + a discretization step:
    the final position is the center of the volume
    """

    user_info_defaults = {
        "discretize_volume": (
            None,
            {
                "doc": "Name of the volume (e.g. the crystal) whose centre gives the "
                "position of the single. All the hits must be inside this volume (one of "
                "its copies), or the simulation stops. When the position of the single "
                "(e.g. an energy-weighted centroid) is outside this volume, the single "
                "goes to the nearest copy among those of its hits; these singles are "
                "counted in number_of_snapped_singles.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        # warning : inherit from DigitizerAdderActor but should not use its
        # constructor because it adds an output
        ActorBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.__initcpp__()

    def __initcpp__(self):
        # python 3.8 complains about init not called, we add explicit call to
        # GateDigitizerAdderActor here (not needed for py > 3.8)
        g4.GateDigitizerAdderActor.__init__(self, self.user_info)
        g4.GateDigitizerReadoutActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})
        # singles whose position was outside discretize_volume (set at the end)
        self.number_of_snapped_singles = 0

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        if self.user_info.discretize_volume is None:
            fatal('Please, set the option "discretize_volume"')
        check_volume_name_option(self, "discretize_volume")

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        DigitizerAdderActor.set_group_by_depth(self)
        depth = self.simulation.volume_manager.get_volume(
            self.discretize_volume
        ).volume_depth_in_tree
        self.SetDiscretizeVolume(self.discretize_volume, depth)
        g4.GateDigitizerReadoutActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in end_simulation_action().
        g4.GateDigitizerReadoutActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)
        self.number_of_snapped_singles = self.GetNumberOfSnappedSingles()


class DigitizerChargeInductionActor(
    DigitizerWithRootOutput, g4.GateDigitizerChargeInductionActor
):
    """
    Charge induction and readout by pixel, for a semiconductor crystal with
    a pixelated anode (e.g. CZT, CdTe).

    Input: hits (TotalEnergyDeposit, PostPosition, PreStepUniqueVolumeID,
    GlobalTime). Output: one digi per (event, crystal, pixel), whose energy
    is the signal of the pixel and whose position is the centre of the
    pixel (PostPosition, global; PostPositionLocal, local with z = 0), with
    the pixel indices (PixelIndexX, PixelIndexY) and the earliest time of
    the hits that contribute. The attributes with a policy
    (attribute_policies) are taken from the hit chosen by the policy; the
    other attributes are copied from the hit with the largest contribution
    to the pixel. One event can give several digi (several pixels).

    The crystal is the attached volume (a box). The pixel grid is in its
    local XY plane: either given (pixel_size, number_of_pixels, centred on
    the origin of the crystal: the crystal can be one monolithic box), or
    read from a repeated pixel volume, daughter of the crystal
    (pixel_volume): the pixel of a hit is then the copy of the pixel volume
    it is in.

    For each hit of energy E at depth z (distance to the cathode) and for
    the pixel of the hit and its 8 neighbours (neighbours = 1):
    signal[pixel] += E x eta(z, dx, dy), with (dx, dy) the position of the
    hit relative to the centre of the pixel, and eta one of two tables
    (eta_own for the pixel of the hit, eta_neighbour for the others),
    computed from the weighting potential of a pad, the trapping of the
    electrons and holes and the charge cloud (see opengate.actors.chargeinduction),
    or given by the user. Then the gain and the threshold.

    With neighbours = 0 and tables = "unit", the actor is a plain readout by
    pixel (sum of the deposits per pixel).
    """

    user_info_defaults = {
        "input_digi_collection": (
            "Hits",
            {
                "doc": "Digi collection to be used as input (hits).",
            },
        ),
        "pixel_size": (
            [2.46 * g4_units.mm, 2.46 * g4_units.mm],
            {
                "doc": "Size of a pixel (pitch) along the local X and Y axes of the crystal. "
                "Ignored if pixel_volume is set.",
            },
        ),
        "number_of_pixels": (
            [128, 16],
            {
                "doc": "Number of pixels along the local X and Y axes of the crystal. "
                "The grid is centred on the origin of the crystal. Ignored if pixel_volume is set.",
            },
        ),
        "pixel_volume": (
            None,
            {
                "doc": "Name of a repeated pixel volume, daughter of the crystal "
                "(RepeatParametrisedVolume, the volume it repeats, or a volume with several "
                "translations). The pixel grid (pitch, number, centre) is read from the "
                "positions of its copies, which must form a full regular grid in the XY plane "
                "of the crystal; the pixel of a hit is the copy it is in.",
            },
        ),
        "pad_size": (
            None,
            {
                "doc": "Size of the anode pads along X and Y (None: the pitch, no gap). With "
                "smaller pads, the weighting potential is computed for pads separated by gaps; "
                "the electrons are still collected by the pad of the pixel they drift in.",
            },
        ),
        "cathode_side": (
            "+z",
            {
                "doc": "Side of the cathode in the local coordinate system of the crystal "
                "('+z' or '-z'). The anode (pixels) is on the other side.",
                "allowed_values": ("+z", "-z"),
            },
        ),
        "neighbours": (
            1,
            {
                "doc": "0: only the pixel of the hit gets a signal; 1: also the 8 pixels around (3 x 3).",
                "allowed_values": (0, 1),
            },
        ),
        "group_by_attribute": (
            "",
            {
                "doc": "Name of an int attribute of the input digi (empty: none). The hits of "
                "an event are also grouped by its value: with the SplitCopyIDAttribute, the "
                "copies of a splitting give separate signals (as the adder option).",
            },
        ),
        "electron_mean_path": (
            np.inf,
            {
                "doc": "Mean drift path of the electrons before trapping (inf: no trapping).",
            },
        ),
        "hole_mean_path": (
            0.0,
            {
                "doc": "Mean drift path of the holes before trapping (0: the holes do not move).",
            },
        ),
        "charge_cloud_sigma": (
            0.0,
            {
                "doc": "Sigma of the Gaussian charge cloud on the anode plane (0: no sharing by the cloud).",
            },
        ),
        "tables": (
            None,
            {
                "doc": "None: tables computed from the pixel size, the pad size, the thickness of "
                "the crystal, electron_mean_path, hole_mean_path and charge_cloud_sigma. "
                "'unit': eta_own = 1 and eta_neighbour = 0 (no induction). "
                "Otherwise a dict or a .npz file with the keys z, x, y (regular axes) and "
                "eta_own, eta_neighbour (shape (len(z), len(x), len(y))), and optionally "
                "the separable cloud term: cloud_x, cloud_y, cloud_z with their regular axes "
                "cloud_x_axis, cloud_y_axis, cloud_z_axis (see opengate.actors.chargeinduction).",
            },
        ),
        "table_resolution": (
            [512, 16, 121],
            {
                "doc": "Computation of the weighting potential: number of cells per period, "
                "number of pixels per period, number of nodes along the depth.",
            },
        ),
        "gain": (
            1.0,
            {
                "doc": "Factor applied to the signal of each pixel.",
            },
        ),
        "signal_threshold": (
            1 * g4_units.keV,
            {
                "doc": "Signals (after the gain) below this value are dropped (negative ones always are).",
            },
        ),
        "hit_position": (
            "post",
            {
                "doc": "Position of a hit: 'post' (PostPosition) or 'middle' (middle of "
                "PrePosition and PostPosition; PrePosition required in the hits).",
                "allowed_values": ("post", "middle"),
            },
        ),
        "attribute_policies": (
            {},
            {
                "doc": "Dictionary {attribute name: policy} to choose, for some attributes, "
                "which hit gives its value to the digi of a pixel. Same policies as "
                "DigitizerAdderActor; 'energy_winner' is the hit with the largest "
                "contribution to the signal of the pixel.",
            },
        ),
        "skip_attributes": (
            [],
            {
                "doc": "Attributes of the input not copied to the output.",
            },
        ),
        "clear_every": (
            1e5,
            {
                "doc": "Clear the output collection every this number of events (memory).",
            },
        ),
    }

    computed_attributes = (
        "TotalEnergyDeposit",
        "PostPosition",
        "PostPositionLocal",
        "GlobalTime",
        "PixelIndexX",
        "PixelIndexY",
    )

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        self.induction_tables = None
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigitizerChargeInductionActor.__init__(self, self.user_info)
        self.AddActions({"StartSimulationAction", "EndSimulationAction"})

    def __getstate__(self):
        return_dict = super().__getstate__()
        return_dict["induction_tables"] = None
        return return_dict

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        if isinstance(self.attached_to, (list, tuple)):
            fatal(
                f"The actor '{self.name}' must be attached to a single volume (the crystal)."
            )
        if len(self.pixel_size) != 2 or len(self.number_of_pixels) != 2:
            fatal(
                f"The actor '{self.name}': pixel_size and number_of_pixels must have two values."
            )
        if self.pad_size is not None and len(self.pad_size) != 2:
            fatal(f"The actor '{self.name}': pad_size must have two values.")
        if self.electron_mean_path <= 0:
            fatal(f"The actor '{self.name}': electron_mean_path must be positive.")
        if self.hole_mean_path < 0 or self.charge_cloud_sigma < 0:
            fatal(
                f"The actor '{self.name}': hole_mean_path and charge_cloud_sigma must be >= 0."
            )
        check_attribute_policies(self, self.computed_attributes)
        if self.pixel_volume is not None:
            self.get_pixel_volume()

    def get_pixel_volume(self):
        """The repeated pixel volume (the repeater if the user gave the repeated volume)."""
        from ..geometry.volumes import RepeatParametrisedVolume

        vm = self.simulation.volume_manager
        name = self.pixel_volume
        if not isinstance(name, str):
            name = name.name
        vol = vm.get_volume(name)
        if not isinstance(vol, RepeatParametrisedVolume):
            for v in vm.volumes.values():
                if (
                    isinstance(v, RepeatParametrisedVolume)
                    and v.user_info["repeated_volume_name"] == name
                ):
                    vol = v
                    break
        mother = vol.mother if isinstance(vol.mother, str) else vol.mother.name
        crystal = self.attached_to
        if not isinstance(crystal, str):
            crystal = crystal.name
        if mother != crystal:
            fatal(
                f"The actor '{self.name}': the pixel volume '{vol.name}' must be a daughter of "
                f"the crystal '{crystal}', while its mother is '{mother}'."
            )
        return vol

    def pixel_grid(self):
        """
        Pixel size, number of pixels, centre of the grid (local XY of the
        crystal) and, if a pixel volume is set, the indices of the pixel of
        each copy number (else None).
        """
        from .chargeinduction import grid_from_positions, pixel_centres_of_volume

        if self.pixel_volume is None:
            return list(self.pixel_size), list(self.number_of_pixels), [0, 0], None
        vol = self.get_pixel_volume()
        size, number, center, ix, iy = grid_from_positions(pixel_centres_of_volume(vol))
        return size, number, center, (ix, iy)

    def crystal_thickness(self, size, number, center):
        vol = self.simulation.volume_manager.get_volume(self.attached_to)
        if vol.type_name not in ("Box", "BoxVolume"):
            fatal(
                f"The actor '{self.name}' must be attached to a Box volume (the crystal), "
                f"while '{vol.name}' is a {vol.type_name}."
            )
        for i in (0, 1):
            g = number[i] * size[i] / 2 + abs(center[i])
            if g > vol.size[i] / 2 * (1 + 1e-9):
                warning(
                    f"The pixel grid of the actor '{self.name}' goes beyond the crystal "
                    f"'{vol.name}' along axis {'XY'[i]}."
                )
        return vol.size[2]

    def compute_induction_tables(self, pitch, thickness):
        from .chargeinduction import induction_tables, unit_tables, read_tables

        if self.tables is None:
            n, n_period, n_z = self.table_resolution
            return induction_tables(
                pitch,
                thickness,
                electron_path=self.electron_mean_path,
                hole_path=self.hole_mean_path,
                cloud_sigma=self.charge_cloud_sigma,
                n=n,
                n_period=n_period,
                n_z=n_z,
                pad_size=self.pad_size,
            )
        if isinstance(self.tables, str) and self.tables == "unit":
            return unit_tables(pitch, thickness)
        return read_tables(self.tables)

    def initialize(self):
        DigitizerBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        from .chargeinduction import table_origin_and_spacing, cloud_tables

        DigitizerBase.StartSimulationAction(self)
        vol = self.simulation.volume_manager.get_volume(self.attached_to)
        size, number, center, copies = self.pixel_grid()
        thickness = self.crystal_thickness(size, number, center)
        self.SetGrid(size, number, center)
        if copies is not None:
            self.SetPixelVolume(vol.volume_depth_in_tree + 1, copies[0], copies[1])
        self.induction_tables = self.compute_induction_tables(size, thickness)
        t = self.induction_tables
        origin, spacing = table_origin_and_spacing(t)
        self.SetTables(t["eta_own"], t["eta_neighbour"], origin, spacing)
        c = cloud_tables(t)
        if c is not None:
            self.SetCloudTables(*c)
        self.SetCrystalDepth(vol.volume_depth_in_tree)
        self.SetCrystalThickness(thickness)
        g4.GateDigitizerChargeInductionActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        g4.GateDigitizerChargeInductionActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)


class PhaseSpaceActor(DigitizerWithRootOutput, g4.GatePhaseSpaceActor):
    """
    Similar to HitsCollectionActor : store a list of hits.
    The hits can be stored when entering, exiting, first time seen or always (all hits stored).
    """

    user_info_defaults = {
        "attributes": (
            [],
            {
                "doc": "FIXME",
            },
        ),
        "store_absorbed_event": (
            False,
            {
                "doc": "FIXME",
            },
        ),
        "debug": (
            False,
            {
                "doc": "print debug info",
            },
        ),
        "steps_to_store": (
            "entering",
            {
                "doc": "Define when to store the hits, can be 'entering', 'exiting', 'first' or 'all'. "
                "Or several values separated by a space. When 'exiting' is used with multiple "
                "attached_to volumes, exit transitions are resolved independently for each "
                "attached physical volume. ",
                # "allowed_values": ["entering", "exiting", "first", "all"], # can be multiple
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        DigitizerBase.__init__(self, *args, **kwargs)
        # self._add_user_output_root()
        self.total_number_of_entries = 0
        self.number_of_absorbed_events = 0
        self.__initcpp__()

    def __initcpp__(self):
        g4.GatePhaseSpaceActor.__init__(self, self.user_info)

    def resolve_and_validate_config(self, context=None):
        super().resolve_and_validate_config(context=context)
        if isinstance(self.steps_to_store, str):
            requested_steps = self.steps_to_store.split()
        else:
            requested_steps = list(self.steps_to_store)
        allowed_steps = {"entering", "exiting", "first", "all"}
        unknown_steps = [step for step in requested_steps if step not in allowed_steps]
        if unknown_steps:
            fatal(
                f"Unknown steps_to_store values {unknown_steps} for actor '{self.name}'. "
                f"Allowed values are {sorted(allowed_steps)}."
            )
        self.user_info.steps_to_store = " ".join(requested_steps)

    def initialize(self):
        DigitizerBase.initialize(self)
        if "exiting" in self.steps_to_store:
            # The attached physical volumes are set later, once Geant4 has
            # constructed them (initialize_attached_physical_volumes).
            self.ClearAttachedPhysicalVolumes()
        if "entering" in self.steps_to_store:
            self.SetStoreEnteringStepFlag(True)
        if "exiting" in self.steps_to_store:
            self.SetStoreExitingStepFlag(True)
        if "first" in self.steps_to_store:
            self.SetStoreFirstStepInVolumeFlag(True)
        if "all" in self.steps_to_store:
            self.SetStoreAllStepsFlag(True)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        DigitizerBase.StartSimulationAction(self)
        g4.GatePhaseSpaceActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        # Keep this trampoline thin: do not put functional Python logic here.
        # Concrete Python-side finalization belongs in finalize_simulation().
        g4.GatePhaseSpaceActor.EndSimulationAction(self)
        DigitizerBase.EndSimulationAction(self)

    def finalize_simulation(self):
        """Capture phase-space summary counters and finalize ROOT output."""
        self.number_of_absorbed_events = self.GetNumberOfAbsorbedEvents()
        self.total_number_of_entries = self.GetTotalNumberOfEntries()
        if self.total_number_of_entries == 0:
            self.warn_user(
                f"Empty output, no particles stored in {self.get_output_path()}"
            )
        DigitizerBase.finalize_simulation(self)


class DigiAttributeProcessDefinedStepInVolumeActor(
    ActorBase, g4.GateDigiAttributeProcessDefinedStepInVolumeActor
):
    """
    This actor is use when the user create a ProcessDefinedStepAttribute.
    The actor is automatically created and use to store how many time a given process (process_name)
    occur in a given volume (attached_to).
    This actor is not intended to be used directly by the user.
    """

    user_info_defaults = {
        "process_name": (None, {}),
    }

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigiAttributeProcessDefinedStepInVolumeActor.__init__(
            self, self.user_info
        )

    def initialize(self):
        ActorBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        ActorBase.StartSimulationAction(self)
        g4.GateDigiAttributeProcessDefinedStepInVolumeActor.StartSimulationAction(self)


class ProcessDefinedStepInVolumeAttributeLegacy:
    """
    Legacy wrapper based on an internal hidden actor.

    Replaced by the auxiliary attribute
    ``ProcessDefinedStepInVolumeAttribute``. This legacy wrapper is kept for
    compatibility and will be deprecated soon.
    """

    def __init__(self, sim, process_name, volume_name):
        warning(
            "ProcessDefinedStepInVolumeAttributeLegacy has been replaced by the auxiliary "
            "attribute ProcessDefinedStepInVolumeAttribute and will be deprecated soon."
        )
        self.name = f"ProcessDefinedStep__{process_name}__{volume_name}"
        self.actor = sim.add_actor(
            "DigiAttributeProcessDefinedStepInVolumeActor", self.name
        )
        self._process_name = process_name
        self._volume_name = volume_name
        self.actor.attached_to = volume_name
        self.actor.process_name = process_name
        # self.actor.priority = 1  # FIXME before other

    @property
    def process_name(self):
        return self._process_name

    @property
    def volume_name(self):
        return self._volume_name

    @process_name.setter
    def process_name(self, value):
        fatal(f"Cannot change dynamically the process name")

    @volume_name.setter
    def volume_name(self, value):
        fatal(f"Cannot change dynamically the volume name")


class DigiAttributeLastProcessDefinedStepInVolumeActor(
    ActorBase, g4.GateDigiAttributeLastProcessDefinedStepInVolumeActor
):
    """
    This actor is use when the user create a ProcessDefinedStepAttribute.
    The actor is automatically created and use to store how many time a given process (process_name)
    occur in a given volume (attached_to).
    This actor is not intended to be used directly by the user.
    """

    user_info_defaults = {}

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDigiAttributeLastProcessDefinedStepInVolumeActor.__init__(
            self, self.user_info
        )

    def initialize(self):
        ActorBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        ActorBase.StartSimulationAction(self)
        g4.GateDigiAttributeLastProcessDefinedStepInVolumeActor.StartSimulationAction(
            self
        )


class LastProcessDefinedStepInVolumeAttributeLegacy:
    """
    Legacy wrapper based on an internal hidden actor.

    Replaced by the auxiliary attribute
    ``LastProcessDefinedStepInVolumeAttribute``. This legacy wrapper is kept
    for compatibility and will be deprecated soon.
    """

    def __init__(self, sim, volume_name):
        warning(
            "LastProcessDefinedStepInVolumeAttributeLegacy has been replaced by the auxiliary "
            "attribute LastProcessDefinedStepInVolumeAttribute and will be deprecated soon."
        )
        self.name = f"LastOccuringProcess__{volume_name}"
        self.actor = sim.add_actor(
            "DigiAttributeLastProcessDefinedStepInVolumeActor", self.name
        )
        self._volume_name = volume_name
        self.actor.attached_to = volume_name
        # self.actor.priority = 1  # FIXME before other

    @property
    def volume_name(self):
        return self._volume_name

    @volume_name.setter
    def volume_name(self, value):
        fatal(f"Cannot change dynamically the volume name")


process_cls(DigitizerBase)
process_cls(DigitizerWithRootOutput)
process_cls(DigitizerAdderActor)
process_cls(DigitizerBlurringActor)
process_cls(DigitizerDeadTimeActor)
process_cls(DigitizerPileupActor)
process_cls(DigitizerSpatialBlurringActor)
process_cls(DigitizerEfficiencyActor)
process_cls(DigitizerEnergyWindowsActor)
process_cls(DigitizerHitsCollectionActor)
process_cls(DigitizerProjectionActor)
process_cls(CoincidenceSorterActor)
process_cls(DigitizerReadoutActor)
process_cls(DigitizerChargeInductionActor)
process_cls(PhaseSpaceActor)
process_cls(DigiAttributeProcessDefinedStepInVolumeActor)
process_cls(DigiAttributeLastProcessDefinedStepInVolumeActor)
