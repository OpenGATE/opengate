import numpy as np
import os
from math import prod
from numbers import Real
from scipy.spatial.transform import Rotation
from pathlib import Path

import opengate_core as g4
from .base import ActorBase
from ..exception import fatal
from ..utility import g4_units
from ..image import (
    update_image_py_to_cpp,
    get_py_image_from_cpp_image,
    images_have_same_domain,
    resample_itk_image_like,
    itk_image_from_array,
    divide_itk_images,
    scale_itk_image,
)
from ..geometry.utility import get_transform_world_to_local
from ..base import process_cls
from .actoroutput import (
    ActorOutputSingleImage,
    ActorOutputSingleMeanImage,
    ActorOutputQuotientImage,
    ActorOutputSingleImageWithVariance,
    UserInterfaceToActorOutputImage,
)
from .dataitems import (
    ItkImageDataItem,
    SingleItkImage,
)


class AMFImageDataItem(ItkImageDataItem):
    """Preserve VectorImage components across simulation subprocesses."""

    def __getstate__(self):
        """Serialize vector pixels and spatial metadata for subprocess transfer."""
        import itk

        state = self.__dict__.copy()
        if self.data is not None and self.data.GetNumberOfComponentsPerPixel() > 1:
            state["data"] = {
                "amf_vector": itk.array_from_image(self.data),
                "spacing": tuple(self.data.GetSpacing()),
                "origin": tuple(self.data.GetOrigin()),
                "direction": itk.array_from_matrix(self.data.GetDirection()),
            }
        return state

    def __setstate__(self, state):
        """Restore an ITK vector image without losing its component count."""
        import itk

        data = state.get("data")
        if isinstance(data, dict) and "amf_vector" in data:
            image = itk.image_from_array(data["amf_vector"], is_vector=True)
            image.SetSpacing(data["spacing"])
            image.SetOrigin(data["origin"])
            image.SetDirection(itk.matrix_from_array(data["direction"]))
            state["data"] = image
        self.__dict__.update(state)


class SingleAMFImage(SingleItkImage):
    _data_item_classes = (AMFImageDataItem,)


class ActorOutputAMFImage(ActorOutputSingleImage):
    """AMF values are finalized dose means, so generic job addition is invalid."""

    data_container_class = SingleAMFImage

    def plan_merge(self, mode="as_configured"):
        """Reject job merging because AMF outputs contain finalized dose means."""
        fatal("AMFActor does not support merging finalized outputs from jobs")

    def end_of_run(self, run_index):
        # AMF supports a single finalized run. Keep its container directly;
        # the generic summation/ITK duplicator is unnecessary (and the Python
        # ITK duplicator convenience function does not handle double vectors).
        """Retain the single finalized run without generic image addition."""
        if run_index != 0:
            fatal("AMFActor supports one run interval only")
        if self.merge_data_after_simulation:
            self.merged_data = self.data_per_run[run_index]
        if not self.keep_data_per_run:
            self.data_per_run.pop(run_index)


process_cls(ActorOutputAMFImage)


class VoxelDepositActor(ActorBase):
    """Base class which holds user input parameters common to all actors
    that deposit quantities in a voxel grid, e.g. the DoseActor.
    """

    # hints for IDE
    size: list
    spacing: list
    translation: list
    rotation: list
    repeated_volume_index: int
    hit_type: str
    output: str
    img_coord_system: str
    output_coordinate_system: str

    user_info_defaults = {
        "size": (
            [10, 10, 10],
            {
                "doc": "Size of the dose grid in number of voxels [N_x, N_y, N_z]. Expects a list of integer values of size 3.",
            },
        ),
        "spacing": (
            [1 * g4_units.mm, 1 * g4_units.mm, 1 * g4_units.mm],
            {
                "doc": "Voxel spacing vector along the [x, y, z] coordinates with units. "
                "The user sets the units by multiplication with g4_units.XX. "
                "The default unit is g4_unit.mm amd the default spacing is [1, 1, 1] [g4_units.mm]",
            },
        ),
        "translation": (
            [0 * g4_units.mm, 0 * g4_units.mm, 0 * g4_units.mm],
            {
                "doc": "Translation vector to (optionally) translate the image in along [x, y, z] from the center of the attached volume. The default unit is g4_units.mm and default value is the unity operation [0, 0, 0] * g4_units.mm. ",
            },
        ),
        "rotation": (
            Rotation.identity().as_matrix(),
            {
                "doc": "Rotation matrix to (optionally) rotate the image. Default is the identiy matrix.",
            },
        ),
        "repeated_volume_index": (
            0,
            {
                "doc": "Index of the repeated volume (G4PhysicalVolume) to which this actor is attached. "
                "For non-repeated volumes, this value is always 0. ",
            },
        ),
        "hit_type": (
            "random",
            {
                "doc": "For advanced users: define the position of interaction to which the deposited quantity is associated to, "
                "i.e. at the Geant4 PreStepPoint, PostStepPoint, or somewhere in between (middle or (uniform) random). In doubt use/start with random.",
                "allowed_values": ("random", "pre", "post", "middle"),
            },
        ),
        "output": (
            None,
            {
                "deprecated": "The output filename is now set via output_filename relative to the output "
                "directory of the simulation, which can be set via sim.output_dir. "
                "If no output_filename is provided, it will be generated automatically. "
                "To specify whether the actor output should be written to disk, use write_to_disk=True/False."
            },
        ),
        "img_coord_system": (
            None,
            {
                "deprecated": "The user input parameter 'img_coord_system' is deprecated. "
                "Use my_actor.output_coordinate_system='attached_to_image' instead, "
                "where my_actor should be replaced with your actor object. ",
            },
        ),
        "output_coordinate_system": (
            "local",
            {
                "doc": "This command sets the reference coordinate system, which can be the local volume (attached_to commmand), global or attached to image.",
                "allowed_values": ("local", "global", "attached_to_image", None),
            },
        ),
    }

    def __init__(self, *args, **kwargs) -> None:
        ActorBase.__init__(self, *args, **kwargs)

    def check_user_input(self):
        if self.output_coordinate_system == "attached_to_image":
            if not hasattr(
                self.attached_to_volume, "native_translation"
            ) or not hasattr(self.attached_to_volume, "native_rotation"):
                fatal(
                    f"User input 'output_coordinate_system' = {self.output_coordinate_system} "
                    f"of actor {self.name} is not compatible "
                    f"with the volume to which this actor is attached: "
                    f"{self.attached_to} ({self.attached_to_volume.volume_type})"
                )

    def initialize(self):
        super().initialize()

        msg = (
            f"cannot be used in actor {self.name} "
            f"because the volume ({self.attached_to}, {self.attached_to_volume.type_name}) "
            f"to which the actor is attached does not support it. "
        )
        if isinstance(self.spacing, str) and self.spacing == "like_image_volume":
            if not hasattr(self.attached_to_volume, "spacing"):
                fatal("spacing = 'like_image_volume' " + msg)
            self.spacing = self.attached_to_volume.spacing
        if isinstance(self.size, str) and self.size == "like_image_volume":
            if not hasattr(self.attached_to_volume, "size_pix"):
                fatal("size = 'like_image_volume' " + msg)
            self.size = self.attached_to_volume.size_pix

    def get_physical_volume_name(self):
        # init the origin and direction according to the physical volume
        # (will be updated in the BeginOfRun)
        if self.repeated_volume_index is None:
            repeated_volume_index = 0
        else:
            repeated_volume_index = self.repeated_volume_index
        try:
            g4_phys_volume = self.attached_to_volume.g4_physical_volumes[
                repeated_volume_index
            ]
        except IndexError:
            fatal(
                f"Error in the actor {self.type_name} named {self.name}. "
                f"Could not find the physical volume with index {repeated_volume_index} "
                f"in volume '{self.attached_to}' to which this actor is attached. "
            )
        # Return the real physical volume name
        return str(g4_phys_volume.GetName())

    def _update_output_coordinate_system(self, which_output, run_index):
        """Method to be called at the end of a run.
        Note: The output image is aligned with the volume to which the actor as attached
        at the beginning of a run. So for the option output_coordinate_system='global',
        nothing has to be done here.
        """
        size = np.array(self.size)
        spacing = np.array(self.spacing)
        origin = -size * spacing / 2.0 + spacing / 2.0

        translation = np.array(self.translation)
        # the slicing "[:3]" is required for 4D images (3D image of histograms)
        origin_local = (
            Rotation.from_matrix(self.rotation).apply(origin[:3]) + translation[:3]
        )

        # image centered at (0,0,0), no rotation
        if self.output_coordinate_system is None:
            self.user_output[which_output].set_image_properties(
                run_index,
                origin=origin.tolist(),
                rotation=Rotation.identity().as_matrix(),
            )
        # image centered at self.translation and rotated by self.rotation,
        # i.e. in the reference frame of the volume to which the actor is attached.
        elif self.output_coordinate_system in ("local",):
            if size.shape != origin_local.shape:
                # special case for 4D images
                origin_local = np.append(origin_local, [0])
            self.user_output[which_output].set_image_properties(
                run_index, origin=origin_local.tolist(), rotation=self.rotation
            )
        # only applicable if the attached_to volume is an image volume
        # as 'local', but considering the origin and direction (rotation) of the image
        # used to create the image volume. Useful overlay output and image volume for further analysis
        elif self.output_coordinate_system in ("attached_to_image",):
            native_origin_image = self.attached_to_volume.native_translation
            native_rotation_image = self.attached_to_volume.native_rotation
            origin_wrt_image = (
                Rotation.from_matrix(native_rotation_image).apply(origin_local)
                + native_origin_image
            )
            rotation_wrt_image = np.matmul(native_rotation_image, self.rotation)

            self.user_output[which_output].set_image_properties(
                run_index, origin=origin_wrt_image.tolist(), rotation=rotation_wrt_image
            )
        elif self.output_coordinate_system in ("global",):
            translation_phys_vol, rotation_phys_vol = get_transform_world_to_local(
                self.attached_to_volume, self.repeated_volume_index
            )
            origin_global = (
                Rotation.from_matrix(rotation_phys_vol).apply(origin_local)
                + translation_phys_vol
            )
            rotation_global = np.matmul(rotation_phys_vol, self.rotation)
            self.user_output[which_output].set_image_properties(
                run_index, origin=origin_global.tolist(), rotation=rotation_global
            )
        else:
            fatal(
                f"Illegal parameter 'output_coordinate_system': {self.output_coordinate_system}"
            )

    def prepare_output_for_run(self, output_name, run_index, **kwargs):
        self._assert_output_exists(output_name)
        # self.user_output[output_name].size = self.size
        # self.user_output[output_name].spacing = self.spacing
        self.user_output[output_name].create_empty_image(
            run_index, self.size, self.spacing, origin=self.translation, **kwargs
        )

    def fetch_from_cpp_image(self, output_name, run_index, *cpp_image):
        self._assert_output_exists(output_name)
        data = []
        for i, cppi in enumerate(cpp_image):
            if self.user_output[output_name].get_active(item=i):
                py_image = get_py_image_from_cpp_image(cppi, view=False)
                # FIXME: not needed, I think, because get_py_image_from_cpp_image copies spacing and origin
                # There is an empty image already which has served as storage for meta info like size and spacing.
                # So we get this info back
                # py_image.CopyInformation(
                #     self.user_output[output_name].get_data(run_index, item=i)
                # )
                data.append(py_image)
            else:
                data.append(None)
        self.user_output[output_name].store_data(run_index, *data)

    def push_to_cpp_image(self, output_name, run_index, *cpp_image, copy_data=True):
        self._assert_output_exists(output_name)
        for i, cppi in enumerate(cpp_image):
            if self.user_output[output_name].get_active(item=i):
                update_image_py_to_cpp(
                    self.user_output[output_name].get_data(run_index, item=i),
                    cppi,
                    copy_data,
                )

    def EndOfRunActionMasterThread(self, run_index):
        # inform actor output that this run is over
        for u in self.user_output.values():
            if u.get_active(item="all"):
                u.end_of_run(run_index)
        return 0

    def StartSimulationAction(self):
        self.SetPhysicalVolumeName(self.get_physical_volume_name())
        # inform actor output that this simulation is starting
        for u in self.user_output.values():
            if u.get_active(item="any"):
                u.start_of_simulation()

    def EndSimulationAction(self):
        # inform actor output that this simulation is over and write data
        for u in self.user_output.values():
            if u.get_active(item="any"):
                u.end_of_simulation()


def _setter_hook_ste_of_mean_unbiased(self, value):
    if value is True:
        self.ste_of_mean = True
    return value


def _setter_hook_ste_of_mean(self, value):
    if value is True:
        self.square = True
        self.use_more_ram = True
    return value


def _setter_hook_uncertainty(self, value):
    if value is True:
        self.square = True
    return value


def _setter_hook_uncertainty_goal(self, value):
    if value is not None and (value < 0.0 or value > 1.0):
        fatal(
            f"Uncertainty goal must be > 0 and < 1, where 1 means 100%. The provided value is: {value}"
        )
    return value


class DoseActor(VoxelDepositActor, g4.GateDoseActor):
    """Computes the deposited energy or absorbed dose in the volume to which it is attached.
    It creates a virtual voxelized scoring image, whose shape and position can be defined by the user.
    """

    # hints for IDE
    score_in: str

    user_info_defaults = {
        "square": (
            True,
            {
                "doc": "This option will provide an additional output image with the squared energy (or dose) deposited per event. This image can be used to calculate the variance of the output variable, as Var(X) = E[X^2] - E[X]^2. This option enables the E[X^2] image.",
                "deprecated": "Use: my_actor.square.active=True/False "
                "to request uncertainty scoring of the respective quantity, "
                "where 'my_actor' should be your actor object. "
                "Note: activating user_output.edep_uncertainty or user_output.dose_uncertainty "
                "implies activating user_output.square. ",
            },
        ),
        "uncertainty": (
            True,
            {
                "doc": "This option will create an additional output image providing the uncertainty of the scored variable (dose or edep).",
                "deprecated": "Use: my_actor.dose_uncertainty.active=True/False and"
                "my_actor.user_output.edep_uncertainty.active=True/False "
                "to request uncertainty scoring of the respective quantity, "
                "where 'my_actor' should be your actor object. ",
                # "setter_hook": _setter_hook_uncertainty,
            },
        ),
        "dose": (
            False,
            {
                "doc": "This option will enable the calculation of the dose image.",
                "deprecated": "Use: my_actor.dose.active=True/False "
                "to request the actor to score dose, "
                "where 'my_actor' should be your actor object. "
                "By default, only the deposited energy is scored. ",
            },
        ),
        "to_water": (
            False,
            {
                "doc": "This option will convert the dose image to dose to water.",
                "deprecated": "Use my_dose_actor.score_in='G4_WATER' instead. ",
            },
        ),
        "score_in": (
            "material",
            {
                "doc": """The score_in command allows to convert the Dose or Edep from the material, which is defined in the geometry, to any user defined material. Note, that this does not change the material definition in the geometry. The default value is 'material', which means that no conversion is performed and the LET to the local material is scored. You can use any material defined in the simulation or pre-defined by Geant4 such as 'G4_WATER', which may be one of the most use cases of this functionality.
                """,
            },
        ),
        "fast_SPR_calculation": (
            False,
            {
                "doc": "If True, the stopping power ratio for the conversion of dose to dose to material "
                "is assumed constant with energy and it is calculated only once for each "
                "interacting particle and voxel's material combinations. If False, on the fly calculation "
                "of the SPR is performed. The former option will speed-up the calculation, the latter has better accuracy.",
            },
        ),
        "reference_energy_SPR": (
            50,
            {
                "doc": "Energy in Mev used for the calculation of SPR, when fast_SPR_calculation = True.",
            },
        ),
        "transition_energy_SPR": (
            10,
            {
                "doc": "When fast_SPR_calculation = True, the fast calculation will be performed only for particles with energy > transition_energy_SPR.",
            },
        ),
        "ste_of_mean": (
            False,
            {
                "doc": "Calculate the standard error of the mean. Only working in MT mode and the number of threads are considered the sample. To have a meaningful uncertainty at least 8 threads are needed.",
                "setter_hook": _setter_hook_ste_of_mean,
                "deactivated": True,
            },
        ),
        "ste_of_mean_unbiased": (
            False,
            {
                "doc": "Similar to ste_of_mean, but compensates for a bias in ste_of_mean for small sample sizes (<8).  ",
                "setter_hook": _setter_hook_ste_of_mean_unbiased,
                "deactivated": True,
            },
        ),
        "uncertainty_goal": (
            None,
            {
                "doc": "If set, it defines the statistical uncertainty goal. The simulation will stop once the statistical uncertainty is smaller or equal this value.",
                "setter_hook": _setter_hook_uncertainty_goal,
            },
        ),
        "uncertainty_first_check_after_n_events": (
            1e4,
            {
                "doc": "Only applies if uncertainty_goal is set True: Number of events after which uncertainty is evaluated the first time. "
                "After the first evaluation, the value is updated with an estimation of the N events needed to achieve the uncertainty goal, Therefore it is recommended to select a sufficiently large number so the uncertainty of the uncertainty is not too large.",
            },
        ),
        "uncertainty_top_voxels_count": (
            10,
            {
                "doc": "Only applies if uncertainty_goal is set True: the N voxels with the highest edep will be used to calculate a 'mean maximum' of the edep in the image.",
            },
        ),
        "uncertainty_voxel_edep_threshold": (
            0.7,
            {
                "doc": "Only applies if uncertainty_goal is set True: The threshold must range between [0, 1] and represents the fraction relative to the 'mean maximum' edep value in the image. "
                "Only voxels with value above this threshold are used for the uncertainty calculation.",
            },
        ),
        "uncertainty_overshoot_factor_N_events": (
            1.05,
            {
                "doc": "Only applies if uncertainty_goal is set True: Factor multiplying the estimated N events needed to achieve the uncertainty goal, to ensure convergence.",
            },
        ),
        "dose_calc_on_the_fly": (
            False,
            {
                "doc": "FIXME",
                "deactivated": True,
            },
        ),
    }

    user_output_config = {
        "edep_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "item_config_overrides": {
                0: {"suffix": "edep"},
                1: {"suffix": "edep_squared"},
                "uncertainty": {"suffix": "edep_uncertainty"},
            },
            "interfaces": {
                "edep": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": True,
                },
                "edep_squared": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "edep_uncertainty": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "dose_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "item_config_overrides": {
                0: {"suffix": "dose"},
                1: {"suffix": "dose_squared"},
                "uncertainty": {"suffix": "dose_uncertainty"},
            },
            "interfaces": {
                "dose": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "dose_squared": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "dose_uncertainty": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "density": {
            "actor_output_class": ActorOutputSingleMeanImage,
            "active": False,
        },
        "counts": {
            "actor_output_class": ActorOutputSingleImage,
            "active": False,
        },
    }

    def __init__(self, *args, **kwargs):
        VoxelDepositActor.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateDoseActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
                "BeginOfRunAction",
                "EndOfRunAction",
                "BeginOfEventAction",
                "SteppingAction",
                "EndOfEventAction",
            }
        )

    def create_density_image_from_image_volume(self, deposit_image):
        if self.attached_to_volume.volume_type != "ImageVolume":
            fatal(
                f"Cannot calculate the density map from the ImageVolume "
                f"because this actor is attached to a {self.attached_to_volume.volume_type}. "
            )

        density_image = self.attached_to_volume.create_density_image()
        if images_have_same_domain(deposit_image, density_image) is False:
            density_image = resample_itk_image_like(
                density_image, deposit_image, 0, linear=True
            )
        return density_image

    def initialize(self, *args):
        """
        At the start of the run, the image is centered according to the coordinate system of
        the attached volume. This function computes the correct origin = center + translation.
        Note that there is a half-pixel shift to align according to the center of the pixel,
        like in ITK.
        """
        self.check_user_input()

        VoxelDepositActor.initialize(self)

        # the edep component has to be active in any case
        self.user_output.edep_with_uncertainty.set_active(True, item=0)

        # Make sure the squared component (item 1) is active if any of the quantities relying on it are active
        if (
            self.user_output.edep_with_uncertainty.get_active(
                item=("uncertainty", "std", "variance")
            )
            is True
            or self.uncertainty_goal is not None
        ):
            # activate the squared component, but avoid writing it to disk
            # because the user has not activated it and thus most likely does not want it
            if not self.user_output.edep_with_uncertainty.get_active(item=1):
                self.user_output.edep_with_uncertainty.set_write_to_disk(False, item=1)
                self.user_output.edep_with_uncertainty.set_active(
                    True, item=1
                )  # activate squared component

        # Make sure the squared component (item 1) is active if any of the quantities relying on it are active
        if (
            self.user_output.dose_with_uncertainty.get_active(
                item=("uncertainty", "std", "variance")
            )
            is True
        ):
            # activate the dose component
            self.user_output.dose_with_uncertainty.set_active(True, item=0)
            # activate the squared component, but avoid writing it to disk
            # because the user has not activated it and thus most likely does not want it
            if not self.user_output.dose_with_uncertainty.get_active(item=1):
                self.user_output.dose_with_uncertainty.set_write_to_disk(False, item=1)
                self.user_output.dose_with_uncertainty.set_active(
                    True, item=1
                )  # activate squared component

        if (
            self.user_output.density.get_active() is True
            and self.attached_to_volume.volume_type != "ImageVolume"
        ):
            fatal(
                "The dose actor can only produce a density map if it is attached to an ImageVolume. "
                f"This actor is attached to a {self.attached_to_volume.volume_type} volume. "
            )

        self.InitializeUserInfo(self.user_info)  # C++ side
        # Set the flags on C++ side so the C++ knows which quantities need to be scored
        self.SetEdepSquaredFlag(
            self.user_output.edep_with_uncertainty.get_active(item=1)
        )
        self.SetDoseFlag(self.user_output.dose_with_uncertainty.get_active(item=0))
        self.SetDoseSquaredFlag(
            self.user_output.dose_with_uncertainty.get_active(item=1)
        )
        # item=0 is the default
        self.SetCountsFlag(self.user_output.counts.get_active())
        self.SetScoreInMaterial(self.score_in)
        self.SetFastSPRCalculationFlag(self.fast_SPR_calculation)
        self.SetReferenceEnergySPR(self.reference_energy_SPR)
        self.SetTransitionEnergySPR(self.transition_energy_SPR)

        # variables for stop on uncertainty functionality
        if self.uncertainty_goal is None:
            self.SetUncertaintyGoal(0)
        else:
            self.SetUncertaintyGoal(self.uncertainty_goal)
            n_voxels = self.size[0] * self.size[1] * self.size[2]
            if (
                self.uncertainty_top_voxels_count <= 0
                or self.uncertainty_top_voxels_count > n_voxels
            ):
                fatal(
                    "uncertainty_top_voxels_count must be greater than 0 and cannot be bigger than the number of voxels in the image. "
                )
            self.SetTopVoxelsCount(self.uncertainty_top_voxels_count)
            self.SetThreshEdepPerc(self.uncertainty_voxel_edep_threshold)
            self.SetOvershoot(self.uncertainty_overshoot_factor_N_events)
            self.SetNbEventsFirstCheck(int(self.uncertainty_first_check_after_n_events))

        # Set the physical volume name on the C++ side
        # self.SetPhysicalVolumeName(self.get_physical_volume_name())
        self.InitializeCpp()

    def BeginOfRunActionMasterThread(self, run_index):
        self.prepare_output_for_run("edep_with_uncertainty", run_index)
        self.push_to_cpp_image(
            "edep_with_uncertainty",
            run_index,
            self.cpp_edep_image,
            self.cpp_edep_squared_image,
        )

        if self.user_output.dose_with_uncertainty.get_active(item="any"):
            self.prepare_output_for_run("dose_with_uncertainty", run_index)
            self.push_to_cpp_image(
                "dose_with_uncertainty",
                run_index,
                self.cpp_dose_image,
                self.cpp_dose_squared_image,
            )

        if self.user_output.counts.get_active():
            self.prepare_output_for_run("counts", run_index)
            self.push_to_cpp_image("counts", run_index, self.cpp_counts_image)

        g4.GateDoseActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        self.fetch_from_cpp_image(
            "edep_with_uncertainty",
            run_index,
            self.cpp_edep_image,
            self.cpp_edep_squared_image,
        )
        self._update_output_coordinate_system("edep_with_uncertainty", run_index)
        self.user_output.edep_with_uncertainty.set_number_of_samples(
            run_index, self.NbOfEvent
        )

        if self.user_output.dose_with_uncertainty.get_active(item="any"):
            self.fetch_from_cpp_image(
                "dose_with_uncertainty",
                run_index,
                self.cpp_dose_image,
                self.cpp_dose_squared_image,
            )
            self._update_output_coordinate_system("dose_with_uncertainty", run_index)
            self.user_output.dose_with_uncertainty.set_number_of_samples(
                run_index, self.NbOfEvent
            )
            # divide by voxel volume and scale to unit Gy
            if self.user_output.dose_with_uncertainty.get_active(item=0):
                self.user_output.dose_with_uncertainty.data_per_run[run_index].data[
                    0
                ] /= (g4_units.Gy * self.spacing[0] * self.spacing[1] * self.spacing[2])
            if self.user_output.dose_with_uncertainty.get_active(item=1):
                # in the squared component 1, the denominator needs to be squared
                self.user_output.dose_with_uncertainty.data_per_run[run_index].data[
                    1
                ] /= (
                    g4_units.Gy * self.spacing[0] * self.spacing[1] * self.spacing[2]
                ) ** 2

        if self.user_output.counts.get_active():
            self.fetch_from_cpp_image("counts", run_index, self.cpp_counts_image)
            self._update_output_coordinate_system("counts", run_index)
            self.user_output.counts.set_number_of_samples(run_index, self.NbOfEvent)

        # density image
        if self.user_output.density.get_active():
            edep_image = self.user_output.edep_with_uncertainty.get_data(
                run_index, item=0
            )
            self.user_output.density.store_data(
                run_index, self.create_density_image_from_image_volume(edep_image)
            )
            self.user_output.density.set_number_of_samples(run_index, self.NbOfEvent)

        VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)

        return 0

    def EndSimulationAction(self):
        g4.GateDoseActor.EndSimulationAction(self)
        VoxelDepositActor.EndSimulationAction(self)


class TLEDoseActor(DoseActor, g4.GateTLEDoseActor):
    """
    TLE = Track Length Estimator.
    """

    energy_min: float
    range_type: str
    max_range: float
    database: str

    user_info_defaults = {
        "energy_min": (
            0.0,
            {"doc": "Kill the gamma if below this energy"},
        ),
        "tle_threshold": (
            np.inf,
            {
                "doc": "Define a criterium to enable TLE or not. It can be in terms of gamma energy or in secondary particle range depending on the provided tle_threshold_type"
            },
        ),
        "tle_threshold_type": (
            "None",
            {
                "doc": "Define the type of range lim provided to hTLE. It could be applied without threshold (None), by energy (energy), or by the range of an electron with the full gamma energy (max range) or the average transfered energy (average range)."
            },
        ),
        "database": (
            "EPDL",
            {
                "doc": "which database to use",
                "allowed_values": ("EPDL", "NIST"),  # "simulated" does not work
            },
        ),
        "split_step_in_voxels": (
            True,
            {
                "doc": "If True (default), the TLE deposit of a photon step is split "
                "among the dose voxels crossed by the step, in proportion to the "
                "length in each voxel (exact, hit_type is not used for these steps). "
                "If False, the whole deposit goes to one voxel, chosen with "
                "hit_type: more variance when the steps are longer than the dose "
                "voxels (dose grid finer than or not aligned with the image "
                "voxels, voxel_navigation='regular').",
            },
        ),
    }

    def __initcpp__(self):
        g4.GateTLEDoseActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunAction",
                "BeginOfEventAction",
                "SteppingAction",
                "PreUserTrackingAction",
                "EndOfRunAction",
            }
        )

    def initialize(self, *args):
        if self.score_in != "material":
            fatal(
                f"TLEDoseActor cannot score in {self.score_in}, only 'material' is allowed."
            )
        super().initialize(args)


def _setter_hook_score_in_let_actor(self, value):
    if value.lower() in ("g4_water", "g4water"):
        """Assuming a misspelling of G4_WATER and correcting it to correct spelling; Note that this is rather dangerous operation."""
        return "G4_WATER"
    else:
        return value


class LETActor(VoxelDepositActor, g4.GateLETActor):
    """This actor scores the Linear Energy Transfer (LET) on a voxel grid in the volume to which the actor is attached. Note that the LET Actor puts a virtual grid on the volume it is attached to. Any changes on the LET Actor will not influence the geometry/material or physics of the particle tranpsort simulation."""

    # hints for IDE
    averaging_method: str
    score_in: str

    user_info_defaults = {
        "averaging_method": (
            "dose_average",
            {
                "doc": "The LET actor returns either dose or fluence (also called track) average. Select the type with this command.",
                "allowed_values": ("dose_average", "track_average"),
            },
        ),
        "score_in": (
            "G4_WATER",
            {
                "doc": "The score_in command allows to convert the LET from the material, "
                "which is defined in the geometry, to any user defined material. "
                "Note that this does not change the material definition in the geometry. "
                "The default value is 'material', which means that no conversion is "
                "performed and the LET to the local material is scored. "
                "You can use any material defined in the simulation "
                "or pre-defined by Geant4 such as 'G4_WATER', "
                "which may be one of the most use cases of this functionality.",
                "setter_hook": _setter_hook_score_in_let_actor,
            },
        ),
        "separate_output": (
            False,
            {
                "doc": "FIXME",
                "deprecated": "Denominator and numerator images are automatically handled and stored. ",
            },
        ),
    }

    user_output_config = {
        "let": {
            "actor_output_class": ActorOutputQuotientImage,
            "interfaces": {
                "numerator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": True,
                    "write_to_disk": False,
                },
                "denominator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": True,
                    "write_to_disk": False,
                },
                "let": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "quotient",
                    "write_to_disk": True,
                    "active": True,
                    "suffix": None,  # default suffix would be 'let', but we prefer no suffix
                },
            },
        },
    }

    def __init__(self, *args, **kwargs):
        VoxelDepositActor.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateLETActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
                "BeginOfEventAction",
            }
        )

    def initialize(self):
        """
        At the start of the run, the image is centered according to the coordinate system of
        the attached volume. This function computes the correct origin = center + translation.
        Note that there is a half-pixel shift to align according to the center of the pixel,
        like in ITK.
        """
        VoxelDepositActor.initialize(self)

        self.check_user_input()

        self.InitializeUserInfo(self.user_info)
        # Set the physical volume name on the C++ side
        # self.SetPhysicalVolumeName(self.get_physical_volume_name())
        self.InitializeCpp()

    def BeginOfRunActionMasterThread(self, run_index):
        self.prepare_output_for_run("let", run_index)
        # self.prepare_output_for_run("let_numerator", run_index)
        # self.prepare_output_for_run("let_denominator", run_index)

        self.push_to_cpp_image(
            "let", run_index, self.cpp_numerator_image, self.cpp_denominator_image
        )
        g4.GateLETActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        self.fetch_from_cpp_image(
            "let", run_index, self.cpp_numerator_image, self.cpp_denominator_image
        )
        self._update_output_coordinate_system("let", run_index)
        self.user_output.let.set_number_of_samples(run_index, self.NbOfEvent)

        VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)
        return 0

    def EndSimulationAction(self):
        g4.GateLETActor.EndSimulationAction(self)
        VoxelDepositActor.EndSimulationAction(self)


def _setter_hook_lookup_table_path(self, path):
    if not os.path.exists(path):
        raise ValueError(f"Lookup table path {path} does not exist.")
    return path


class BeamQualityActor(VoxelDepositActor, g4.GateBeamQualityActor):
    """
    BeamQualityActor:
    Handles the logic for RE, RBE and potentially other actors

    """

    user_info_defaults = {
        "energy_per_nucleon": (
            False,
            {
                "doc": "The kinetic energy in the table is the energy per nucleon MeV/n, else False.",
            },
        ),
        "model": (
            "RE",
            {
                "doc": "which model is used to calculate beam quality.",
                "allowed_values": ("mMKM", "LEM1lda", "RE"),
            },
        ),
        "score_in": (
            "material",
            {
                "doc": """The score_in command allows to convert the scored quantity from the material, which is defined in the geometry, to any user defined material. Note, that this does not change the material definition in the geometry. The default value is 'material', which means that no conversion is performed and the quantity to the local material is scored. You can use any material defined in the simulation or pre-defined by Geant4 such as 'G4_WATER', which may be one of the most use cases of this functionality.
                """,
            },
        ),
        "lookup_table_path": (
            "",
            {
                # FIXME: this appears to be a file-backed input but is still
                # modeled as a plain string-like parameter rather than a Path.
                "doc": "path of the z*_1d or alpha_z table.",
                "setter_hook": _setter_hook_lookup_table_path,
            },
        ),
        "lookup_table": (
            None,
            {
                "doc": "z*_1d or alpha_z table. Read by the actor.",
            },
        ),
    }
    scored_quantity = "alpha"
    user_output_config = {
        f"{scored_quantity}_mix": {
            "actor_output_class": ActorOutputQuotientImage,
            "interfaces": {
                f"{scored_quantity}_numerator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": True,
                    "write_to_disk": False,
                },
                f"{scored_quantity}_denominator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": True,
                    "write_to_disk": False,
                },
                f"{scored_quantity}_mix": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "quotient",
                    "write_to_disk": True,
                    "active": True,
                    # "suffix": None,  # default suffix would be 'alpha_mix', but we prefer no suffix
                },
            },
        },
        "beta_mix": {
            "actor_output_class": ActorOutputQuotientImage,
            "interfaces": {
                "beta_numerator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                    "write_to_disk": False,
                },
                "beta_denominator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                    "write_to_disk": False,
                },
                "beta_mix": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "quotient",
                    "write_to_disk": True,
                    "active": False,
                    # "suffix": None,  # default suffix would be 'beta_mix', but we prefer no suffix
                },
            },
        },
    }

    def __init__(self, *args, **kwargs):
        # Init parent
        VoxelDepositActor.__init__(self, *args, **kwargs)
        # calculate some internal variables
        self.element_to_atomic_number_dict = {
            "H": 1,
            "He": 2,
            "Li": 3,
            "Be": 4,
            "B": 5,
            "C": 6,
            "N": 7,
            "O": 8,
            "F": 9,
            "Ne": 10,
        }
        self.atomic_number_to_mass_dict = {
            1: 1,
            2: 4,
            3: 6.9,
            4: 9,
            5: 10.8,
            6: 12,
            7: 14,
            8: 16,
            9: 19,
            10: 20.2,
        }
        self.lookup_table = None
        self._extend_table_to_zero_and_inft = True
        self.multiple_scoring = False
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateBeamQualityActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
                "BeginOfEventAction",
            }
        )

    def initialize(self):
        """
        At the start of the run, the image is centered according to the coordinate system of
        the attached volume. This function computes the correct origin = center + translation.
        Note that there is a half-pixel shift to align according to the center of the pixel,
        like in ITK.
        """

        VoxelDepositActor.initialize(self)

        self.check_user_input()

        if self.lookup_table_path:
            if not Path(self.lookup_table_path).is_file():
                raise ValueError(
                    f"Lookuptable path does not exist or is no file: {self.lookup_table_path}"
                )

            self.read_lookup_table(self.lookup_table_path)

        if self.lookup_table is None:
            raise ValueError(
                "Missing lookup table. Set it manually with the lookup_table attribute or provide a table path to the lookup_table_path attribute."
            )

        if self.multiple_scoring:
            self.user_output.beta_mix.set_active(True, item="all")
            self.user_output.beta_mix.set_write_to_disk(True, item="quotient")

        self.InitializeUserInfo(self.user_info)
        # Set the physical volume name on the C++ side
        # self.SetPhysicalVolumeName(self.get_physical_volume_name())
        self.InitializeCpp()

    def read_lookup_table_txt(self, table_path):
        # Element-Z mapping

        with open(table_path, "r") as f:
            lines = f.readlines()
        # add extra line to sign end of file
        lines.append("\n")
        start_table = False
        end_table = True
        fragments = []
        v_table = []
        for line in lines:
            if "Fragment" in line:
                element = line.split()[1]
                if element in self.element_to_atomic_number_dict:
                    Z = self.element_to_atomic_number_dict[element]
                else:
                    raise ValueError(
                        f"Lookup table inconsistency: cannot convert element name to atomic number: {element}"
                    )
                values = []
                energy = []
                v_table.append([Z])
                fragments.append(Z)
                start_table = True
                end_table = False
            elif line.startswith("\n") == False and start_table:
                # if count == 1:  # energy vector is the same for all Z
                energy.append(float(line.split()[0]))
                values.append(float(line.split()[1]))
            elif not end_table:
                start_table = False
                # if count == 1:
                # e_table.append(energy)
                v_table.append(energy)
                v_table.append(values)  # we want to do this only once per table
                end_table = True
        return v_table, fragments

    def read_lookup_table_csv(self, table_path):
        import pandas as pd

        dataset = pd.read_csv(table_path)
        particles = dataset["particle"].unique()
        fragments = []
        v_table = []
        for p in particles:
            if p in self.element_to_atomic_number_dict:
                Z = self.element_to_atomic_number_dict[p]
            else:
                raise ValueError(
                    f"Lookup table inconsistency: cannot convert element name to atomic number: {p}"
                )
            fragments.append(Z)
            v_table.append([Z])
            energies_p = dataset.loc[dataset["particle"] == p, "meanEnergy"]
            v_table.append(list(energies_p))
            values_p = dataset.loc[dataset["particle"] == p, "z1D*"]
            v_table.append(list(values_p))
        return v_table, fragments

    def read_lookup_table(self, table_path):
        p = Path(table_path)
        if p.suffix == ".txt":
            v_table, fragments = self.read_lookup_table_txt(table_path)
        elif p.suffix == ".csv":
            v_table, fragments = self.read_lookup_table_csv(table_path)
        else:
            raise NotImplementedError(
                "Cannot read lookup table. File type reading not implemented yet."
            )

        self.set_lookup_table(v_table, fragments)

    def set_lookup_table(self, v_table: list, fragments: list):
        element_map = self.element_to_atomic_number_dict
        # convert fragments strings to atomic number if they are
        fragments = [
            element_map[element] if element in element_map else element
            for element in fragments
        ]
        # Check if all values in `a` are positive
        if all(isinstance(x, (int, float)) and x > 0 for x in fragments):
            # Convert all elements in `a` to integers
            fragments = [
                int(x) if isinstance(x, (int, float)) else x for x in fragments
            ]
        else:
            raise ValueError("Non numeric entries in table")
        self.check_table(v_table, fragments)
        # get max and min atomic numbers available
        self.ZMinTable = min(fragments)
        self.ZMaxTable = max(fragments)
        if len(v_table) != 3 * len(fragments):
            raise ValueError(
                f"Error: {len(v_table) = } and {len(fragments) = } are not equal."
            )
        if self.energy_per_nucleon:
            for i in range(1, len(v_table), 3):
                n_nuclei = self.atomic_number_to_mass_dict[
                    v_table[i - 1][0]
                ]  # v_table[i - 1][0] * (1 + float(v_table[i - 1][0] != 1))
                v_table[i] = [x * n_nuclei for x in v_table[i]]
        if self._extend_table_to_zero_and_inft:
            for i in range(1, len(v_table), 3):
                energy_0 = v_table[i][0]
                energy_max = v_table[i][-1]
                if energy_0 > 0:
                    v_table[i].insert(0, 0.0)
                    v_table[i + 1].insert(0, v_table[i + 1][0])
                if energy_max < np.finfo(np.float32).max:
                    # we use a single precision float here to enable on the cpp side the table to be a float instead of a double for more efficient cache use --> future improvmement
                    v_table[i].append(np.finfo(np.float32).max)
                    v_table[i + 1].append(v_table[i + 1][-1])

        self.lookup_table = v_table

    def check_table(self, v_table, fragments):
        if not fragments:
            raise ValueError("Fragment table is empty")
        sorted_fragments = sorted(fragments)
        if not sorted_fragments == list(
            range(sorted_fragments[0], sorted_fragments[0] + len(sorted_fragments))
        ):
            raise ValueError("Fragment list is missing entries")

    def BeginOfRunActionMasterThread(self, run_index):

        self.prepare_output_for_run(f"{self.scored_quantity}_mix", run_index)
        self.push_to_cpp_image(
            f"{self.scored_quantity}_mix",
            run_index,
            self.cpp_numerator_alpha_image,
            self.cpp_denominator_image,
        )

        if self.multiple_scoring:
            self.prepare_output_for_run("beta_mix", run_index)
            self.push_to_cpp_image(
                "beta_mix",
                run_index,
                self.cpp_numerator_beta_image,
                self.cpp_denominator_image,
            )

        g4.GateBeamQualityActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        self.fetch_from_cpp_image(
            f"{self.scored_quantity}_mix",
            run_index,
            self.cpp_numerator_image,
            self.cpp_denominator_image,
        )
        self._update_output_coordinate_system(f"{self.scored_quantity}_mix", run_index)
        self.user_output.__getattr__(
            f"{self.scored_quantity}_mix"
        ).set_number_of_samples(run_index, self.NbOfEvent)
        if self.multiple_scoring:
            self.fetch_from_cpp_image(
                "beta_mix",
                run_index,
                self.cpp_numerator_beta_image,
                self.cpp_denominator_image,
            )
            self._update_output_coordinate_system("beta_mix", run_index)
            self.user_output.beta_mix.set_number_of_samples(run_index, self.NbOfEvent)

        VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)
        return 0

    def EndSimulationAction(self):
        g4.GateBeamQualityActor.EndSimulationAction(self)
        VoxelDepositActor.EndSimulationAction(self)

    def compute_dose_from_edep_img(self, overrides=dict()):
        """
        * cretae mass image:
            - from ct HU units, if dose actor attached to ImageVolume.
            - from material density, if standard volume
        * compute dose as edep_image /  mass_image
        """
        vol_name = self.user_info.attached_to
        vol = self.simulation.volume_manager.get_volume(vol_name)
        vol_type = vol.volume_type

        spacing = np.array(self.user_info.spacing)
        voxel_volume = spacing[0] * spacing[1] * spacing[2]
        Gy = g4_units.Gy

        edep_img = (
            self.user_output.__getattr__(f"{self.scored_quantity}_mix")
            .merged_data.data[1]
            .image
        )

        score_in_material = self.user_info.score_in

        material_database = (
            self.simulation.volume_manager.material_database.g4_materials
        )

        if score_in_material != "material":
            # score in other material
            if score_in_material not in material_database:
                self.simulation.volume_manager.material_database.FindOrBuildMaterial(
                    score_in_material
                )
            density = material_database[score_in_material].GetDensity()
            dose_img = scale_itk_image(edep_img, 1 / (voxel_volume * density * Gy))
        else:
            # divide edep image with the original mass image
            if vol_type == "ImageVolume":
                density_img = vol.create_density_image()
                edep_density = divide_itk_images(
                    img1_numerator=edep_img,
                    img2_denominator=density_img,
                    filterVal=0,
                    replaceFilteredVal=0,
                )
                # divide by voxel volume and convert unit.
                dose_img = scale_itk_image(
                    edep_density, g4_units.cm3 / (Gy * voxel_volume * g4_units.g)
                )
            else:
                if vol.material not in material_database:
                    self.simulation.volume_manager.material_database.FindOrBuildMaterial(
                        vol.material
                    )
                density = material_database[vol.material].GetDensity()
                dose_img = scale_itk_image(edep_img, 1 / (voxel_volume * density * Gy))

        dose_image = ItkImageDataItem(data=dose_img)
        dose_image.copy_image_properties(edep_img)

        return dose_image


class REActor(BeamQualityActor, g4.GateBeamQualityActor):
    scored_quantity = "RE"
    user_output_config = {
        f"{scored_quantity}_mix": {
            "actor_output_class": ActorOutputQuotientImage,
            "interfaces": {
                f"{scored_quantity}_numerator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": True,
                    "write_to_disk": False,
                },
                f"{scored_quantity}_denominator": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": True,
                    "write_to_disk": False,
                },
                f"{scored_quantity}_mix": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "quotient",
                    "write_to_disk": True,
                    "active": True,
                    # "suffix": None,  # default suffix would be 'alpha_mix', but we prefer no suffix
                },
            },
        },
    }


class RBEActor(BeamQualityActor, g4.GateBeamQualityActor):
    """
    RBEActor:
        - mMKM:
            - alpha mix (score separately numerator and denominator)
        - LEM1lda:
            - alpha mix (score separately numerator and denominator)
            - beta mix (score separately numerator and denominator)

        Note: all will also score edep as denominator image -> retrieve dose
    """

    user_info_defaults = {
        "alpha_0": (
            0.172,
            {
                "doc": "mMKM specific fitted parameter, for the calculation of cellline alpha_z per radiation. Unit: Gy-1",
            },
        ),
        "beta_ref": (
            None,
            {
                "doc": "Cellline specific parameter. Initialized according to cell_type.",
            },
        ),
        "F_clin": (
            2.41,
            {
                "doc": "mMKM specific arbituary parameter, the clinical sclaing factor.",
            },
        ),
        "D_cut": (
            30.0,
            {
                "doc": "LEM specific arbituary parameter, the physical dose threshold between linear quadratic and linear cell survival. Unit: Gy.",
            },
        ),
        "r_nucleus": (
            5,
            {
                "doc": "nucleus's radius, in um. Used when rbe_model is LEM",
            },
        ),
        "cell_type": (
            "HSG",
            {
                "doc": "To add new cell types, update the self.cells_radiosensitivity"
                "variable in the init of the actor",
                "allowed_values": ("HSG", "Chordoma"),
            },
        ),
        "write_RBE_dose_image": (
            True,
            {
                "doc": "Do you want to calcu;ate and write to disk RBE and RBE dose images?",
            },
        ),
    }

    user_output_config = BeamQualityActor.user_output_config.copy()
    user_output_config.update(
        {
            "rbe": {
                "actor_output_class": ActorOutputSingleMeanImage,
                "active": False,
            },
            "rbe_dose": {
                "actor_output_class": ActorOutputSingleMeanImage,
                "active": False,
            },
        }
    )

    def __init__(self, *args, **kwargs):
        # Init parent
        BeamQualityActor.__init__(self, *args, **kwargs)

        # internal variables
        self.cells_radiosensitivity = {
            "HSG": {"alpha_ref": 0.764, "beta_ref": 0.0615},
            "Chordoma": {"alpha_ref": 0.1, "beta_ref": 0.05},
        }

        self.s_max = None
        self.lnS_cut = None

        self.__initcpp__()

    def initialize(self):
        """
        At the start of the run, the image is centered according to the coordinate system of
        the attached volume. This function computes the correct origin = center + translation.
        Note that there is a half-pixel shift to align according to the center of the pixel,
        like in ITK.
        """
        VoxelDepositActor.initialize(self)

        self.check_user_input()

        if self.lookup_table_path:
            self.read_lookup_table(self.lookup_table_path)

        if self.lookup_table is None:
            raise ValueError(
                "Missing lookup table. Set it manually with the lookup_table attribute or provide a table path to the lookup_table_path attribute."
            )

        # calculate some internal variables
        self.fAreaNucl = (np.pi * self.r_nucleus**2) * g4_units.um * g4_units.um
        alpha_ref = self.cells_radiosensitivity[self.cell_type]["alpha_ref"]
        beta_ref = self.cells_radiosensitivity[self.cell_type]["beta_ref"]
        self.beta_ref = beta_ref
        self.s_max = alpha_ref + 2 * beta_ref * self.D_cut
        self.fSmax = self.s_max  # set also to cpp
        self.lnS_cut = -beta_ref * self.D_cut**2 - alpha_ref * self.D_cut

        if self.model == "LEM1lda":
            self.multiple_scoring = True
            self.user_output.beta_mix.set_active(True, item="all")
            self.user_output.beta_mix.set_write_to_disk(True, item="quotient")

        self.InitializeUserInfo(self.user_info)
        # Set the physical volume name on the C++ side
        # self.SetPhysicalVolumeName(self.get_physical_volume_name())
        self.InitializeCpp()

    def EndSimulationAction(self):
        g4.GateBeamQualityActor.EndSimulationAction(self)
        if self.model == "mMKM":
            self._postprocess_alpha_numerator_mkm()
        if self.write_RBE_dose_image:
            self.compute_rbe_weighted_dose()
        VoxelDepositActor.EndSimulationAction(self)

    def after_jobs_merge(self):
        # The RBE (and RBE weighted dose) is not merged: it is computed from the
        # merged alpha/beta mix and edep. The mMKM postprocessing of the alpha
        # numerator is already done in each job, and it is linear in the
        # numerator and denominator, so the merged one is correct.
        if self.write_RBE_dose_image:
            self.compute_rbe_weighted_dose()

    def _postprocess_alpha_numerator_mkm(self):
        beta_ref = self.cells_radiosensitivity[self.cell_type]["beta_ref"]
        alpha_mix_numerator_img = self.user_output.__getattr__(
            f"{self.scored_quantity}_mix"
        ).merged_data.data[0]
        alpha_mix_denominator_img = (
            self.user_output.__getattr__(
                f"{self.scored_quantity}_mix"
            ).merged_data.data[1]
            * self.alpha_0
        )
        self.user_output.__getattr__(f"{self.scored_quantity}_mix").merged_data.data[
            0
        ] = (alpha_mix_numerator_img * beta_ref + alpha_mix_denominator_img)

    def compute_rbe_weighted_dose(self):
        alpha_ref = self.cells_radiosensitivity[self.cell_type]["alpha_ref"]
        beta_ref = self.cells_radiosensitivity[self.cell_type]["beta_ref"]
        dose_img = self.compute_dose_from_edep_img()

        if self.model == "mMKM":
            alpha_mix_img = self.user_output.__getattr__(
                f"{self.scored_quantity}_mix"
            ).merged_data.quotient
            log_survival = alpha_mix_img * dose_img * (
                -1
            ) + dose_img * dose_img * beta_ref * (-1)
            log_survival_arr = log_survival.image_array
        elif self.model == "LEM1lda":
            dose_arr = dose_img.image_array
            arr_mask_linear = dose_arr > self.D_cut
            alpha_mix_img = self.user_output.__getattr__(
                f"{self.scored_quantity}_mix"
            ).merged_data.quotient
            sqrt_beta_mix_img = self.user_output.beta_mix.merged_data.quotient

            log_survival_lq = alpha_mix_img * dose_img * (
                -1
            ) + dose_img * dose_img * sqrt_beta_mix_img * sqrt_beta_mix_img * (-1)
            log_survival_lq_arr = log_survival_lq.image_array
            log_survival_linear = (
                alpha_mix_img * self.D_cut * (-1)
                + sqrt_beta_mix_img * sqrt_beta_mix_img * self.D_cut * self.D_cut * (-1)
                + (dose_img + self.D_cut * (-1)) * self.s_max * (-1)
            )
            log_survival_linear_arr = log_survival_linear.image_array

            log_survival_arr = np.zeros(log_survival_lq.image_array.shape)
            log_survival_arr[arr_mask_linear] = log_survival_linear_arr[arr_mask_linear]
            log_survival_arr[~arr_mask_linear] = log_survival_lq_arr[~arr_mask_linear]

        # solve linear quadratic equation to get Dx
        if self.model == "mMKM":
            rbe_dose_arr = (
                (-alpha_ref + np.sqrt(alpha_ref**2 - 4 * beta_ref * log_survival_arr))
                / (2 * beta_ref)
                * self.F_clin
            )
        else:
            arr_mask_linear = log_survival_arr < self.lnS_cut
            rbe_dose_lq_arr = (
                -alpha_ref + np.sqrt(alpha_ref**2 - 4 * beta_ref * log_survival_arr)
            ) / (2 * beta_ref)
            rbe_dose_linear_arr = (
                -log_survival_arr + self.lnS_cut
            ) / self.s_max + self.D_cut
            rbe_dose_arr = np.zeros(log_survival_arr.shape)
            rbe_dose_arr[arr_mask_linear] = rbe_dose_linear_arr[arr_mask_linear]
            rbe_dose_arr[~arr_mask_linear] = rbe_dose_lq_arr[~arr_mask_linear]

        # create new data item for the survival image. Same metadata as the other images, but new image array
        rbedose_img = itk_image_from_array(rbe_dose_arr)
        rbe_weighted_dose_image = ItkImageDataItem(data=rbedose_img)
        rbe_weighted_dose_image.copy_image_properties(dose_img.image)

        rbe_image = rbe_weighted_dose_image / dose_img

        self.user_output.rbe.merged_data = rbe_image
        rbe_path = self.user_output.rbe.get_output_path()

        self.user_output.rbe_dose.merged_data = rbe_weighted_dose_image
        rbe_dose_path = self.user_output.rbe_dose.get_output_path()

        rbe_weighted_dose_image.write(rbe_dose_path)
        rbe_image.write(rbe_path)


class ProductionAndStoppingActor(VoxelDepositActor, g4.GateProductionAndStoppingActor):
    """This actor scores the number of particles stopping or starting in a voxel grid in the volume to which the actor is attached to."""

    # hints for IDE
    method: str

    user_info_defaults = {
        "method": (
            "stopping",
            {
                "doc": "Want to score production or stopping of particles?",
                "allowed_values": ("production", "stopping"),
            },
        )
    }

    user_output_config = {
        "production_stopping": {
            "actor_output_class": ActorOutputSingleImage,
        },
    }

    def __init__(self, *args, **kwargs):
        VoxelDepositActor.__init__(self, *args, **kwargs)

        self.__initcpp__()

    def __initcpp__(self):
        g4.GateProductionAndStoppingActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
                "BeginOfEventAction",
            }
        )

    def initialize(self):
        """
        At the start of the run, the image is centered according to the coordinate system of
        the attached volume. This function computes the correct origin = center + translation.
        Note that there is a half-pixel shift to align according to the center of the pixel,
        like in ITK.
        """
        VoxelDepositActor.initialize(self)

        self.check_user_input()

        self.InitializeUserInfo(self.user_info)
        # Set the physical volume name on the C++ side
        # self.SetPhysicalVolumeName(self.get_physical_volume_name())
        self.InitializeCpp()

    def BeginOfRunActionMasterThread(self, run_index):
        self.prepare_output_for_run("production_stopping", run_index)

        self.push_to_cpp_image("production_stopping", run_index, self.cpp_value_image)
        g4.GateProductionAndStoppingActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        self.fetch_from_cpp_image(
            "production_stopping", run_index, self.cpp_value_image
        )
        self._update_output_coordinate_system("production_stopping", run_index)
        self.user_output.production_stopping.set_number_of_samples(
            run_index, self.NbOfEvent
        )

        VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)
        return 0

    def EndSimulationAction(self):
        g4.GateProductionAndStoppingActor.EndSimulationAction(self)
        VoxelDepositActor.EndSimulationAction(self)


class FluenceActor(VoxelDepositActor, g4.GateFluenceActor):
    """
    FluenceActor: compute a 3D map of fluence
    FIXME: add scatter order and uncertainty
    """

    # hints for IDE
    score_by_process: bool
    user_info_defaults = {
        "score_by_process": (
            False,
            {
                "doc": "If yes, realise imgs where scattering processes are also recorded separately",
            },
        ),
    }

    user_output_config = {
        "counts_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "counts": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": True,
                },
                "counts_squared": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "counts_uncertainty": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "compton_counts_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "counts_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "counts_squared_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "counts_uncertainty_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "rayleigh_counts_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "counts_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "counts_squared_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "counts_uncertainty_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "secondaries_counts_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "counts_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "counts_squared_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "counts_uncertainty_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "primaries_counts_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "counts_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "counts_squared_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "counts_uncertainty_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "energy_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "energy": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "energy_squared": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "energy_uncertainty": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "compton_energy_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "energy_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "energy_squared_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "energy_uncertainty_compton": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "rayleigh_energy_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "energy_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "energy_squared_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "energy_uncertainty_rayleigh": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "secondaries_energy_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "energy_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "energy_squared_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "energy_uncertainty_secondaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
        "primaries_energy_with_uncertainty": {
            "actor_output_class": ActorOutputSingleImageWithVariance,
            "interfaces": {
                "energy_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 0,
                    "active": False,
                },
                "energy_squared_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": 1,
                    "active": False,
                },
                "energy_uncertainty_primaries": {
                    "interface_class": UserInterfaceToActorOutputImage,
                    "item": "uncertainty",
                    "active": False,
                },
            },
        },
    }

    def __init__(self, *args, **kwargs):
        VoxelDepositActor.__init__(self, *args, **kwargs)
        self.__initcpp__()
        self.list_of_processes = ["compton", "rayleigh", "secondaries", "primaries"]
        self.list_of_output_counts = [
            self.user_output.compton_counts_with_uncertainty,
            self.user_output.rayleigh_counts_with_uncertainty,
            self.user_output.secondaries_counts_with_uncertainty,
            self.user_output.primaries_counts_with_uncertainty,
        ]
        self.list_of_counts_images = [
            self.cpp_counts_compton_image,
            self.cpp_counts_rayleigh_image,
            self.cpp_counts_secondaries_image,
            self.cpp_counts_primaries_image,
        ]
        self.list_of_counts_squared_images = [
            self.cpp_counts_squared_compton_image,
            self.cpp_counts_squared_rayleigh_image,
            self.cpp_counts_squared_secondaries_image,
            self.cpp_counts_squared_primaries_image,
        ]
        self.list_of_output_energy = [
            self.user_output.compton_energy_with_uncertainty,
            self.user_output.rayleigh_energy_with_uncertainty,
            self.user_output.secondaries_energy_with_uncertainty,
            self.user_output.primaries_energy_with_uncertainty,
        ]

        self.list_of_energy_images = [
            self.cpp_energy_compton_image,
            self.cpp_energy_rayleigh_image,
            self.cpp_energy_secondaries_image,
            self.cpp_energy_primaries_image,
        ]
        self.list_of_energy_squared_images = [
            self.cpp_energy_squared_compton_image,
            self.cpp_energy_squared_rayleigh_image,
            self.cpp_energy_squared_secondaries_image,
            self.cpp_energy_squared_primaries_image,
        ]

        self.list_of_energy_images = [
            self.cpp_energy_compton_image,
            self.cpp_energy_rayleigh_image,
            self.cpp_energy_secondaries_image,
            self.cpp_energy_primaries_image,
        ]
        self.list_of_energy_squared_images = [
            self.cpp_energy_squared_compton_image,
            self.cpp_energy_squared_rayleigh_image,
            self.cpp_energy_squared_secondaries_image,
            self.cpp_energy_squared_primaries_image,
        ]

    def __initcpp__(self):
        g4.GateFluenceActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "StartSimulationAction",
                "BeginOfRunActionMasterThread",
                "BeginOfRunAction",
                "EndOfRunActionMasterThread",
                "SteppingAction",
                "BeginOfEventAction",
                "EndOfRunAction",
            }
        )

    @property
    def last_process_actor_name(self):
        return f"{self.name}_processes"

    def resolve_and_validate_config(self, context=None):
        VoxelDepositActor.resolve_and_validate_config(self, context=context)
        # The scoring by process needs the last process of each track, given by
        # a helper actor. It is only added when needed (it is called at each
        # step in the whole world), and only once: it is already there when the
        # simulation is created again from a json file (jobs).
        if self.score_by_process:
            actors = self.simulation.actor_manager.actors
            helper = actors.get(self.last_process_actor_name)
            if helper is None:
                helper = self.simulation.add_actor(
                    "DigiAttributeLastProcessDefinedStepInVolumeActor",
                    self.last_process_actor_name,
                )
                helper.attached_to = self.simulation.world.name
                # its step action must come before the one of this actor
                helper.priority = self.priority - 1
                helper.resolve_and_validate_config(context=context)

    def initialize(self):
        VoxelDepositActor.initialize(self)
        self.check_user_input()
        secondary_flag = self.user_info.score_by_process
        self.user_output.counts_with_uncertainty.set_active(True, item=0)
        if secondary_flag:
            for user_output_images in self.list_of_output_counts:
                user_output_images.set_active(True, item=0)
        if (
            self.user_output.counts_with_uncertainty.get_active(
                item=("uncertainty", "std", "variance")
            )
            is True
        ):
            # activate the squared component, but avoid writing it to disk
            # because the user has not activated it and thus most likely does not want it
            if not self.user_output.counts_with_uncertainty.get_active(item=1):
                self.user_output.counts_with_uncertainty.set_write_to_disk(
                    False, item=1
                )
                self.user_output.counts_with_uncertainty.set_active(
                    True, item=1
                )  # activate squared component
                if secondary_flag:
                    for user_output_images in self.list_of_output_counts:
                        user_output_images.set_write_to_disk(False, item=1)
                        user_output_images.set_active(
                            True, item=1
                        )  # activate squared component

        if secondary_flag:
            if self.user_output.counts_with_uncertainty.get_active(item=1):
                for user_output_images in self.list_of_output_counts:
                    user_output_images.set_active(
                        True, item=1
                    )  # activate squared component
            if self.user_output.energy_with_uncertainty.get_active(item=1):
                for user_output_images in self.list_of_output_energy:
                    user_output_images.set_active(
                        True, item=1
                    )  # activate squared component

        if (
            self.user_output.energy_with_uncertainty.get_active(
                item=("uncertainty", "std", "variance")
            )
            is True
        ):
            # activate the squared component, but avoid writing it to disk
            # because the user has not activated it and thus most likely does not want it
            if not self.user_output.energy_with_uncertainty.get_active(item=1):
                self.user_output.energy_with_uncertainty.set_write_to_disk(
                    False, item=1
                )
                self.user_output.energy_with_uncertainty.set_active(
                    True, item=1
                )  # activate squared component
                if secondary_flag:
                    if secondary_flag:
                        for user_output_images in self.list_of_output_energy:
                            user_output_images.set_write_to_disk(False, item=1)
                            user_output_images.set_active(
                                True, item=1
                            )  # activate squared component

        #

        for item in ["uncertainty", "std", "variance"]:
            if secondary_flag:
                if self.user_output.counts_with_uncertainty.get_active(item=item):
                    for user_output_images in self.list_of_output_counts:
                        user_output_images.set_active(True, item=item)
                if self.user_output.energy_with_uncertainty.get_active(item=item):
                    for user_output_images in self.list_of_output_energy:
                        user_output_images.set_active(True, item=item)

        self.InitializeUserInfo(self.user_info)
        self.SetCountsSquaredFlag(
            self.user_output.counts_with_uncertainty.get_active(item=1)
        )
        self.SetEnergyFlag(self.user_output.energy_with_uncertainty.get_active(item=0))
        if (
            self.user_output.energy_with_uncertainty.get_active(item=0)
            and secondary_flag
        ):
            for user_output_image in self.list_of_output_energy:
                user_output_image.set_active(True, item=0)

        self.SetEnergySquaredFlag(
            self.user_output.energy_with_uncertainty.get_active(item=1)
        )
        # Set the physical volume name on the C++ side
        self.InitializeCpp()

    def StartSimulationAction(self):
        VoxelDepositActor.StartSimulationAction(self)
        g4.GateFluenceActor.StartSimulationAction(self)

    def BeginOfRunActionMasterThread(self, run_index):
        self.prepare_output_for_run("counts_with_uncertainty", run_index)
        self.push_to_cpp_image(
            "counts_with_uncertainty",
            run_index,
            self.cpp_counts_image,
            self.cpp_counts_squared_image,
        )
        if self.user_info.score_by_process:
            for process, img, squared_img in zip(
                self.list_of_processes,
                self.list_of_counts_images,
                self.list_of_counts_squared_images,
            ):
                self.prepare_output_for_run(
                    f"{process}_counts_with_uncertainty", run_index
                )
                self.push_to_cpp_image(
                    f"{process}_counts_with_uncertainty",
                    run_index,
                    img,
                    squared_img,
                )

        if self.user_output.energy_with_uncertainty.get_active(item="any"):
            self.prepare_output_for_run("energy_with_uncertainty", run_index)
            self.push_to_cpp_image(
                "energy_with_uncertainty",
                run_index,
                self.cpp_energy_image,
                self.cpp_energy_squared_image,
            )
            if self.user_info.score_by_process:
                for process, img, squared_img in zip(
                    self.list_of_processes,
                    self.list_of_energy_images,
                    self.list_of_energy_squared_images,
                ):
                    self.prepare_output_for_run(
                        f"{process}_energy_with_uncertainty", run_index
                    )
                    self.push_to_cpp_image(
                        f"{process}_energy_with_uncertainty",
                        run_index,
                        img,
                        squared_img,
                    )

        g4.GateFluenceActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        self.fetch_from_cpp_image(
            "counts_with_uncertainty",
            run_index,
            self.cpp_counts_image,
            self.cpp_counts_squared_image,
        )
        self._update_output_coordinate_system("counts_with_uncertainty", run_index)
        self.user_output.counts_with_uncertainty.set_number_of_samples(
            run_index, self.NbOfEvent
        )
        if self.user_info.score_by_process:
            for process, img, squared_img, output in zip(
                self.list_of_processes,
                self.list_of_counts_images,
                self.list_of_counts_squared_images,
                self.list_of_output_counts,
            ):
                self.fetch_from_cpp_image(
                    f"{process}_counts_with_uncertainty", run_index, img, squared_img
                )
                self._update_output_coordinate_system(
                    f"{process}_counts_with_uncertainty", run_index
                )
                output.set_number_of_samples(run_index, self.NbOfEvent)

        if self.user_output.energy_with_uncertainty.get_active(item="any"):
            self.fetch_from_cpp_image(
                "energy_with_uncertainty",
                run_index,
                self.cpp_energy_image,
                self.cpp_energy_squared_image,
            )
            self._update_output_coordinate_system("energy_with_uncertainty", run_index)
            self.user_output.energy_with_uncertainty.set_number_of_samples(
                run_index, self.NbOfEvent
            )
            if self.user_info.score_by_process:
                for process, img, squared_img, output in zip(
                    self.list_of_processes,
                    self.list_of_energy_images,
                    self.list_of_energy_squared_images,
                    self.list_of_output_energy,
                ):
                    self.fetch_from_cpp_image(
                        f"{process}_energy_with_uncertainty",
                        run_index,
                        img,
                        squared_img,
                    )
                    self._update_output_coordinate_system(
                        f"{process}_energy_with_uncertainty", run_index
                    )
                    output.set_number_of_samples(run_index, self.NbOfEvent)

        VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)
        return 0  # required by GateFluenceActor.EndOfRunActionMasterThread

    def EndSimulationAction(self):
        g4.GateFluenceActor.EndSimulationAction(self)
        VoxelDepositActor.EndSimulationAction(self)


class EmCalculatorActor(ActorBase, g4.GateEmCalculatorActor):
    user_info_defaults = {
        "is_ion": (
            True,
            {
                "doc": "Wheather the particle we calculate dedx for is an ion",
            },
        ),
        "particle_name": (
            "",
            {
                "doc": "GenericIon if the particle is ion, else name of the particle",
            },
        ),
        "ion_params": (
            "",
            {
                "doc": "string indicating atomic number and mass, separated by one space. Example '6 12' for C12",
            },
        ),
        "material": (
            "",
            {
                "doc": "Material in which to score dedx",
            },
        ),
        "nominal_energies": (
            [],
            {
                "doc": "List of nominal energies to use to generate the dedx table",
            },
        ),
        "savefile_path": (
            "",
            {
                "doc": "file path to save the table",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateEmCalculatorActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
                "BeginOfRunAction",
                "EndOfRunAction",
                "BeginOfEventAction",
                "SteppingAction",
            }
        )

    def initialize(self, *args):
        if self.is_ion:
            self.particle_name = "GenericIon"
        self.InitializeUserInfo(self.user_info)  # C++ side
        self.InitializeCpp()


class AMFActor(VoxelDepositActor, g4.GateAMFActor):
    """Analytical microdosimetric function for ion steps.

    Supply a validated 576 by 9 tsed coefficient file. The implementation retains
    the source branch's numerical model and supports one run with worker-local scoring.
    See AMF_PORTING_REPORT.md for physical assumptions and publication differences.
    """

    user_info_defaults = {
        "tsed_file_name": (
            "tsed.dat",
            {"doc": "576 rows of nine AMF coefficients.", "is_input_file": True},
        ),
        "microdosimetric_spectra_file_name": (
            "microdosimetric_spectra.dat",
            {
                "doc": "Legacy spectrum filename. The legacy .dat default maps to .mhd; explicit paths are retained."
            },
        ),
        "MicrodosimetricSpectra": (
            True,
            {"doc": "Enable the 400-component lineal-energy spectrum."},
        ),
        "DomainRadius": (
            0.3 * g4_units.um,
            {"doc": "Spherical domain radius, 0.0015 to 0.5 um."},
        ),
        "NucleusRadius": (
            4.5 * g4_units.um,
            {"doc": "Positive nucleus radius, with units."},
        ),
        "AlphaRef": (
            0.217 / g4_units.Gy,
            {
                "doc": "Reference alpha; preserved legacy parameter, unused by this actor."
            },
        ),
        "AlphaNot": (
            0.117 / g4_units.Gy,
            {"doc": "Nonnegative alpha_0, with inverse-dose units."},
        ),
        "BetaRef": (
            0.0615 / g4_units.Gy**2,
            {"doc": "Positive reference beta, with inverse-dose-squared units."},
        ),
    }

    user_output_config = {
        "dose": {
            "actor_output_class": ActorOutputAMFImage,
            "active": True,
            "write_to_disk": False,
        },
        "DoseAveragedLinealEnergy": {
            "actor_output_class": ActorOutputAMFImage,
            "active": False,
        },
        "DoseAveragedLinealEnergySaturationCorrected": {
            "actor_output_class": ActorOutputAMFImage,
            "active": False,
        },
        "Alpha_MCFMKM": {"actor_output_class": ActorOutputAMFImage, "active": True},
        "Beta_MCFMKM": {"actor_output_class": ActorOutputAMFImage, "active": True},
        "microdosimetric_spectra": {
            "actor_output_class": ActorOutputAMFImage,
            "active": True,
        },
    }

    _scalar_outputs = {
        "dose": "cpp_amf_dose_image",
        "DoseAveragedLinealEnergy": "cpp_amf_dose_averaged_lineal_energy",
        "DoseAveragedLinealEnergySaturationCorrected": "cpp_amf_dose_averaged_lineal_energy_saturation_corrected",
        "Alpha_MCFMKM": "cpp_amf_alpha_mcfmkm_image",
        "Beta_MCFMKM": "cpp_amf_beta_mcfmkm_image",
    }

    def __init__(self, *args, **kwargs):
        """Construct the voxel actor and its C++ AMF scoring instance."""
        VoxelDepositActor.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        """Create or restore the C++ actor and register master lifecycle callbacks."""
        g4.GateAMFActor.__init__(self, self.user_info)
        self.AddActions(
            {
                "StartSimulationAction",
                "EndSimulationAction",
                "BeginOfRunActionMasterThread",
                "EndOfRunActionMasterThread",
            }
        )

    def check_user_input(self):
        """Validate one-run attachment, coefficient input, geometry and biology.

        Radii and coefficients use OpenGATE units; invalid configurations
        raise a framework error before C++ image allocation."""
        VoxelDepositActor.check_user_input(self)
        if len(self.simulation.run_timing_intervals) != 1:
            fatal("AMFActor supports one run interval only")
        if not isinstance(self.attached_to, str):
            fatal("AMFActor requires attachment to one volume")
        if not isinstance(self.MicrodosimetricSpectra, bool):
            fatal("AMFActor MicrodosimetricSpectra must be a bool")
        for name in (
            "DomainRadius",
            "NucleusRadius",
            "AlphaRef",
            "AlphaNot",
            "BetaRef",
        ):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, Real)
                or not np.isfinite(value)
            ):
                fatal(f"AMFActor {name} must be a finite number with units")
        radius = self.DomainRadius / g4_units.um
        if not 0.0015 <= radius <= 0.5:
            fatal("AMFActor DomainRadius must be between 0.0015 and 0.5 um")
        if (
            self.NucleusRadius <= 0
            or self.BetaRef <= 0
            or self.AlphaRef < 0
            or self.AlphaNot < 0
        ):
            fatal(
                "AMFActor radii and BetaRef must be positive; alpha parameters must be nonnegative"
            )
        for name in ("size", "spacing", "translation"):
            value = np.asarray(getattr(self, name))
            if (
                value.shape != (3,)
                or value.dtype.kind not in "iuf"
                or not np.all(np.isfinite(value))
            ):
                fatal(f"AMFActor {name} requires three finite numbers")
            if name in ("size", "spacing") and np.any(value <= 0):
                fatal(f"AMFActor {name} must be positive")
            if name == "size" and np.any(value != np.floor(value)):
                fatal("AMFActor size must contain integers")
        # Bound ITK region products and vector allocations before conversion.
        if prod(int(x) for x in self.size) > np.iinfo(np.intp).max // (400 * 8):
            fatal("AMFActor size is too large for a 400-component double image")
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            voxel_volume = np.prod(np.asarray(self.spacing, dtype=float))
        if not np.isfinite(voxel_volume) or voxel_volume <= 0:
            fatal("AMFActor spacing must give a finite positive voxel volume")
        rotation = np.asarray(self.rotation)
        if (
            rotation.shape != (3, 3)
            or rotation.dtype.kind not in "iuf"
            or not np.all(np.isfinite(rotation))
            or not np.allclose(rotation.T @ rotation, np.eye(3))
            or not np.isclose(np.linalg.det(rotation), 1)
        ):
            fatal("AMFActor rotation must be a proper orthogonal 3 by 3 matrix")
        if (
            not isinstance(self.tsed_file_name, (str, Path))
            or not Path(self.tsed_file_name).is_file()
        ):
            fatal(f"AMFActor coefficient file does not exist: {self.tsed_file_name}")
        self.tsed_file_name = str(Path(self.tsed_file_name).resolve())

    def initialize(self):
        """Resolve output paths and freeze AMF configuration before C++ allocation.

        An explicit legacy spectrum filename overrides the output interface.
        Scalars remain computable when spectrum storage is disabled."""
        VoxelDepositActor.initialize(self)
        self.check_user_input()
        self.microdosimetric_spectra.active = bool(
            self.MicrodosimetricSpectra and self.microdosimetric_spectra.active
        )
        legacy_filename = self.microdosimetric_spectra_file_name
        if legacy_filename != "microdosimetric_spectra.dat":
            if not isinstance(legacy_filename, (str, Path)):
                fatal("AMFActor microdosimetric_spectra_file_name must be a path")
            self.microdosimetric_spectra.output_filename = str(legacy_filename)
        elif self.microdosimetric_spectra.output_filename == "auto":
            self.microdosimetric_spectra.output_filename = "microdosimetric_spectra.mhd"
        if (
            self.microdosimetric_spectra.active
            and self.microdosimetric_spectra.write_to_disk
        ):
            filename = self.microdosimetric_spectra.output_filename
            if filename and Path(filename).suffix.lower() not in (
                ".mhd",
                ".mha",
                ".nrrd",
            ):
                fatal(
                    "AMFActor spectra require a vector image filename (.mhd, .mha or .nrrd)"
                )
        self.SetMicrodosimetricSpectraFlag(self.microdosimetric_spectra.active)
        self.SetDoseAveragedLinealEnergyFlag(self.DoseAveragedLinealEnergy.active)
        self.SetDoseAveragedLinealEnergySaturationCorrectedFlag(
            self.DoseAveragedLinealEnergySaturationCorrected.active
        )
        self.SetAlphaMCFMKMFlag(self.Alpha_MCFMKM.active)
        self.SetBetaMCFMKMFlag(self.Beta_MCFMKM.active)
        self.SetDomainRadius(self.DomainRadius)
        self.SetNucleusRadius(self.NucleusRadius)
        self.SetBetaRef(self.BetaRef)
        self.SetAlphaRef(self.AlphaRef)
        self.SetAlphaNot(self.AlphaNot)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def BeginOfRunActionMasterThread(self, run_index):
        """Attach scoring images and start the sole supported run on the master."""
        g4.GateAMFActor.BeginOfRunActionMasterThread(self, run_index)

    def EndOfRunActionMasterThread(self, run_index):
        """Merge workers, fetch finalized images and retain run sample counts.

        The spectrum is a double 3D vector image with 400 components,
        sharing the scalar outputs' spatial coordinate system."""
        import itk

        g4.GateAMFActor.EndOfRunActionMasterThread(self, run_index)
        for name, member in self._scalar_outputs.items():
            if self.user_output[name].get_active():
                self.fetch_from_cpp_image(name, run_index, getattr(self, member))
                self._update_output_coordinate_system(name, run_index)
                self.user_output[name].set_number_of_samples(run_index, self.NbOfEvent)
        if self.microdosimetric_spectra.active:
            # No generic binding exists for itk::VectorImage<double,3>.
            # Copy only after scoring ends, retaining a 3D vector representation.
            image = itk.image_from_array(self.GetSpectraArray(), is_vector=True)
            geometry = get_py_image_from_cpp_image(self.cpp_amf_dose_image)
            # VectorImage.CopyInformation(scalar) also resets its component
            # count. Transfer only spatial properties, retaining 400 channels.
            image.SetSpacing(geometry.GetSpacing())
            image.SetOrigin(geometry.GetOrigin())
            image.SetDirection(geometry.GetDirection())
            self.user_output.microdosimetric_spectra.store_data(run_index, image)
            self._update_output_coordinate_system("microdosimetric_spectra", run_index)
            self.user_output.microdosimetric_spectra.set_number_of_samples(
                run_index, self.NbOfEvent
            )
        for output in self.user_output.values():
            if output.get_active():
                if not np.all(
                    np.isfinite(itk.array_view_from_image(output.get_data(run_index)))
                ):
                    fatal("AMFActor produced nonfinite output")
        return VoxelDepositActor.EndOfRunActionMasterThread(self, run_index)

    def EndSimulationAction(self):
        """Complete image output and write lineal-energy labels in keV/um.

        Labels are written only when the spectrum is active and written
        to disk; the sidecar uses the resolved spectrum filename stem."""
        VoxelDepositActor.EndSimulationAction(self)
        if (
            self.microdosimetric_spectra.active
            and self.microdosimetric_spectra.write_to_disk
        ):
            path = self.microdosimetric_spectra.get_output_path()
            np.savetxt(
                path.with_name(path.stem + "_histo_x_labels.txt"),
                self.GetHistogramLabels(),
                fmt="%.6g",
                header="Histogram x-axis labels (lineal energy in keV/um)",
                comments="#",
            )

    def import_user_output_from_actor(self, *actor, **kwargs):
        """Transfer one subprocess actor result; reject addition of job results.

        Finalized dose means and square-root-mixed beta cannot be merged
        through generic image summation."""
        if len(actor) != 1:
            fatal("AMFActor does not support merging finalized outputs from jobs")
        return ActorBase.import_user_output_from_actor(self, *actor, **kwargs)


process_cls(VoxelDepositActor)
process_cls(DoseActor)
process_cls(TLEDoseActor)
process_cls(LETActor)
process_cls(RBEActor)
process_cls(REActor)
process_cls(BeamQualityActor)
process_cls(FluenceActor)
process_cls(ProductionAndStoppingActor)
process_cls(EmCalculatorActor)

process_cls(AMFActor)
