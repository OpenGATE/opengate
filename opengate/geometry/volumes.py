import re
import os
from typing import List, Optional

import numpy as np
import itk
import json
from anytree import NodeMixin
from scipy.spatial.transform import Rotation

import opengate_core as g4

from ..base import DynamicGateObject, process_cls
from . import solids
from ..utility import ensure_filename_is_str, validate_color
from ..exception import fatal, warning
from ..logger import logger
from ..image import write_itk_image
from ..image import update_image_py_to_cpp, check_image_direction_is_identity
from .utility import (
    vec_np_as_g4,
    rot_np_as_g4,
    ensure_is_g4_transform,
)
from ..decorators import requires_fatal, requires_attribute_fatal
from ..definitions import __world_name__, __gate_list_objects__
from .fields import FieldBase
from ..actors.dynamicactors import (
    VolumeImageChanger,
    VolumeTranslationChanger,
    VolumeRotationChanger,
)
from .materials import create_density_img, write_material_database
from opengate.serialization import dump_json
from opengate.utility import g4_units


def _setter_hook_user_info_rotation(self, rotation_user):
    """Internal function associated with user_info rotation to check its validity."""
    if rotation_user is None:
        rotation = [Rotation.identity().as_matrix()]
    elif isinstance(rotation_user, (np.matrix, np.ndarray)) and rotation_user.shape == (
        3,
        3,
    ):
        # user has provided a single rotation matrix
        rotation = [rotation_user]
    elif isinstance(rotation_user[0], (np.matrix, np.ndarray)) and all(
        [
            isinstance(r, (np.matrix, np.ndarray)) and r.shape == (3, 3)
            for r in rotation_user
        ]
    ):
        # user has provided a list of rotation matrices
        rotation = rotation_user
    else:
        fatal(
            f"The parameter 'rotation' should be a 3x3 array or matrix or a list of such arrays/matrices. "
            f"You provided {rotation_user} for volume {self.name}. "
        )
    return rotation


def _getter_hook_user_info_rotation(self, rotation):
    if len(rotation) == 1:
        return rotation[0]
    else:
        return rotation


def _setter_hook_user_info_translation(self, translation_user):
    # if the user passes a single 3-vector, its first entry will be a number
    # ensure that translation is a list of vectors
    if translation_user is None:
        translation = [np.zeros(3, dtype=float)]
    elif not isinstance(translation_user[0], (__gate_list_objects__, np.ndarray)):
        translation = [np.array(translation_user)]
    else:
        translation = np.array(translation_user)
    if not all([len(t) == 3 for t in translation]):
        fatal(
            f"The translation parameter must be a 3-vector or a list of 3-vectors, "
            f"e.g. [1,2,1] or [[2,4,3], [5,4,7]]. "
            f"For volume {self.name}, you provided: \n{translation_user} for volume {self.name}. "
        )
    return translation


def _getter_hook_user_info_translation(self, translation):
    if len(translation) == 1:
        return translation[0]
    else:
        return translation


def _setter_hook_user_info_mother(self, mother):
    """Hook to be attached to property setter of user info 'mother' in all volumes.

    Checks if new mother is actually different from stored one.\n
    If so, it also tries to inform the volume manager that the volume tree needs an update. \n
    This latter part only applies for volumes which have a volume manager, \n
    i.e. which have been added to a simulation.
    """
    # duck typing: allow volume objects or their name
    try:
        mother_name = mother.name
    except AttributeError:
        mother_name = mother
    if mother_name != self.user_info["mother"]:
        try:
            self.volume_manager._need_tree_update = True
        except AttributeError:
            pass
    return mother_name


def _setter_hook_voxel_materials(self, voxel_materials):
    # make a structured array (https://stackoverflow.com/a/44337962)
    vm = np.array(
        [tuple(row) for row in voxel_materials],
        dtype=np.dtype(
            {"names": ["lower", "upper", "material"], "formats": [float, float, "<U32"]}
        ),
    )
    np.sort(vm, order="lower")
    return vm


def _setter_hook_ensure_array(self, input):
    return np.asarray(input)  # becomes dtype='<U32'


# inherit from NodeMixin to turn the class into a tree node
class VolumeBase(DynamicGateObject, NodeMixin):
    """
    Store information about a geometry volume:
    - G4 objects: Solid, LogicalVolume, PhysicalVolume
    - user parameters: user_info
    - additional data such as: mother, material etc
    """

    user_info_defaults = {
        "mother": (
            __world_name__,
            {
                "doc": "Name of the mother volume.",
                "setter_hook": _setter_hook_user_info_mother,
            },
        ),
        "material": ("G4_AIR", {"doc": "Name of the material"}),
        "translation": (
            [[0, 0, 0]],
            {
                "doc": "3-component vector or list of such vectors defining the translation "
                "w.r.t. the mother. If translation is a list of vectors, "
                "the volume will be repeeted once for each translation vector.",
                "setter_hook": _setter_hook_user_info_translation,
                "getter_hook": _getter_hook_user_info_translation,
                "dynamic": True,
            },
        ),
        "color": (
            [1, 1, 1, 1],
            {
                "doc": (
                    "4 component vector defining the volume's color in visual rendering. "
                    "The first 3 entries are RBG, the 4th is visible/invisible (1 or 0). "
                    "Can also use Geant4 color name strings, e.g. 'red', 'blue', 'cyan' etc. "
                )
            },
        ),
        "style": (
            "default",
            {
                "doc": "Visualization style for this volume. "
                "Can be 'default', 'solid' or 'wireframe'"
            },
        ),
        "rotation": (
            [Rotation.identity().as_matrix()],
            {
                "doc": "3x3 rotation matrix or list of such matrices. "
                "The matrix (matrices) should be np.array or np.matrix."
                "If a list of matrices is provided, the volume will be repeated, "
                "once for each rotation vector.",
                "setter_hook": _setter_hook_user_info_rotation,
                "getter_hook": _getter_hook_user_info_rotation,
                "dynamic": True,
            },
        ),
        "build_physical_volume": (
            True,
            {
                "doc": "Boolean flag (True/False) whether G4 should build a physical volume.",
                "type": bool,
            },
        ),
        "field": (
            None,
            {
                "doc": "Name of the field attached to this volume.",
                "type": str,
            },
        ),
    }

    def __init__(self, *args, template=None, **kwargs):
        # GateObject base class digests all user info provided as kwargs
        # template = kwargs.pop('template', None)
        super().__init__(*args, **kwargs)

        # if a template volume is provided, clone all user info items from it
        # except for the name of course
        if template is not None:
            # FIXME: consider using from_dictionary()
            self.configure_like(template)
            # put back user infos which were explicitly passed as keyword argument
            for k in self.user_info.keys():
                if k != "name" and k in kwargs:
                    setattr(self, k, kwargs[k])

        # this attribute is used internally for the volumes tree
        # do not set it manually!
        self.parent = None

        self._is_constructed = False
        self.volume_engine = None

        # G4 references
        self.g4_world_log_vol = None
        self.g4_logical_volume = None
        self.g4_vis_attributes = None
        # this list contains all physical volumes (in case of repeated volume)
        self.g4_physical_volumes = []
        self.g4_material = None
        self.g4_field_manager = None

        # Field attached to this volume (only one allowed)
        self.field = None

    def close(self):
        self.release_g4_references()
        self.volume_engine = None
        self._is_constructed = False
        super().close()

    def release_g4_references(self):
        self.g4_logical_volume = None
        self.g4_vis_attributes = None
        self.g4_physical_volumes = []
        self.g4_material = None
        self.g4_field_manager = None

    def __getstate__(self):
        return_dict = super().__getstate__()
        # Reset the following references to None because they cannot be pickled
        # They created when running a simulation
        return_dict["g4_logical_volume"] = None
        return_dict["g4_vis_attributes"] = None
        return_dict["g4_physical_volumes"] = []
        return_dict["g4_material"] = None
        return_dict["g4_field_manager"] = None
        return_dict["volume_engine"] = None
        return_dict["_is_constructed"] = False
        return return_dict

    def __finalize_init__(self):
        super().__finalize_init__()
        # need to add this explicitly because anytree does not properly declare
        # the attribute __parent in the NodeMixin.__init__ which leads to falls warnings
        self.known_attributes.add("_NodeMixin__parent")
        self.known_attributes.add("_NodeMixin__children")

    def _update_node(self):
        """Internal method which retrieves the volume object
        from the volume manager based on the mother's name stored as user info 'mother'
        """
        try:
            self.parent = self.volume_manager.get_volume(self.mother)
        except KeyError:
            fatal(
                "Error while trying to update a volume tree node: \n"
                f"Mother volume of {self.name} should be {self.mother}, "
                f"but it cannot be found in the list of volumes in the volume manager."
                f"Known volumes are: \n{self.volume_manager.volumes}"
            )

    def _request_volume_tree_update(self):
        try:
            self.volume_manager.update_volume_tree()
        except AttributeError:
            fatal(
                f"Unable to determine the world volume to which volume named {self.name} belongs. "
                "Probably the volume has not yet been added to the simulation. "
            )

    # # FIXME: maybe store reference to simulation directly, rather than reference to volume_manager?
    @property
    def volume_manager(self):
        # It is not compulsory for a GateObject to belong to a simulation,
        # and the volume might therefore not have any reference to a volume manager
        # (e.g. in volumes created for boolean operations),
        # but without a simulation/volume_manager, the volume is not known to the simulation
        # and certain functionality is unavailable
        if self.simulation is not None:
            return self.simulation.volume_manager
        else:
            return None

    @property
    def volume_type(self):
        return type(self).__name__

    @property
    def world_volume(self):
        self._request_volume_tree_update()
        try:
            self.volume_manager.update_volume_tree()
        except AttributeError:
            fatal(
                f"Unable to determine the world volume to which volume named {self.name} belongs. "
                "Probably the volume has not yet been added to the simulation. "
            )
        try:
            return self.ancestors[
                1
            ]  # index 0 is the volume tree root, index 1 is world level
        except IndexError:  # if no ancestors, this is a world volume already
            return self

    @property
    def volume_depth_in_tree(self):
        self._request_volume_tree_update()
        return len(self.ancestors) - 1  # do not count the tree root

    @property
    def ancestor_volumes(self):
        self._request_volume_tree_update()
        return self.ancestors[1:]  # first item is volume tree root, not a real volume

    @property
    def children_volumes(self):
        self._request_volume_tree_update()
        return self.children

    @property
    def number_of_repetitions(self):
        return len(self.user_info["translation"])

    def get_g4_physical_volume(self, index):
        try:
            return self.g4_physical_volumes[index]
        except IndexError:
            fatal(
                f"No physical volume with repetition index {index} "
                f"found in volume {self.name}. "
            )

    @property
    def translation_list(self):
        """Utility property which always returns a list of translations,
        even if the volume is not repeated and has thus only one translation vector.
        """
        len_rot = len(self.user_info["rotation"])
        if len_rot > 1 and len(self.user_info["translation"]) == 1:
            return self.user_info["translation"] * len_rot
        else:
            return self.user_info["translation"]

    @property
    def rotation_list(self):
        """Utility property which always returns a list of rotations,
        even if the volume is not repeated and has thus only one rotation vector.
        """
        len_trans = len(self.user_info["translation"])
        if len_trans > 1 and len(self.user_info["rotation"]) == 1:
            return self.user_info["rotation"] * len_trans
        else:
            return self.user_info["rotation"]

    @property
    def g4_region(self):
        if self.g4_logical_volume is None:
            return None
        else:
            return self.g4_logical_volume.GetRegion()

    # shortcut to first physical volume
    # FIXME: remove this shortcut. confusingly similar to self.g4_physical_volumes
    @property
    def g4_physical_volume(self):
        return self.g4_physical_volumes[0]

    # shortcuts to G4 variants of user info items 'translation' and 'rotation'
    @property
    def g4_translation(self):
        return [vec_np_as_g4(t) for t in self.translation_list]

    @property
    def g4_rotation(self):
        try:
            return [rot_np_as_g4(r) for r in self.rotation_list]
        except Exception as e:
            fatal(
                f"Unable to create G4 rotation matrix in volume {self.name}. "
                f"\nOriginal error message: {e}."
            )

    @property
    def g4_transform(self):
        g4_translation = self.g4_translation
        g4_rotation = self.g4_rotation
        if len(g4_translation) != len(g4_rotation):
            fatal(
                f"The number of translation vectors and rotation matrices in volume '{self.name}' does not match. "
                f"I found {len(g4_translation)} translations and {len(g4_rotation)} rotations. "
            )
        return [
            ensure_is_g4_transform(t, r) for t, r in zip(g4_translation, g4_rotation)
        ]

    # shortcut to the G4LogicalVolume of the mother
    @property
    def mother_g4_logical_volume(self):
        if self.mother is None:
            return None
        else:
            return g4.G4LogicalVolumeStore.GetInstance().GetVolume(self.mother, False)

    @property
    def mother_volume(self):
        self._update_node()
        return self.parent

    def construct(self):
        if self._is_constructed is False:
            self.construct_material()
            self.construct_solid()
            self.construct_logical_volume()
            # check user info:
            if self.build_physical_volume is True:
                self.construct_physical_volume()
            self._is_constructed = True

    def construct_material(self):
        if self.volume_manager is None:
            fatal(
                f"The volume {self.name} does not seem to be added to the simulation. "
                f"Use sim.volume_manager.add_volume(...) to add it. "
            )
        # retrieve or build the material
        if self.material is None:
            self.g4_material = None
        else:
            self.g4_material = self.volume_manager.find_or_build_material(self.material)

    @requires_attribute_fatal("g4_solid")
    @requires_fatal("g4_material")
    def construct_logical_volume(self):
        self.g4_logical_volume = g4.G4LogicalVolume(
            self.g4_solid, self.g4_material, self.name
        )
        # color
        self.g4_vis_attributes = g4.G4VisAttributes()
        if self.style == "wireframe":
            self.g4_vis_attributes.SetForceWireframe(True)
        elif self.style == "solid":
            self.g4_vis_attributes.SetForceSolid(True)
        color = validate_color(self.color, f"Color error for volume {self.name}: ")
        self.g4_vis_attributes.SetColor(*color)
        self.g4_vis_attributes.SetVisibility(bool(color[3]))
        self.g4_logical_volume.SetVisAttributes(self.g4_vis_attributes)

    def construct_physical_volume(self):
        g4_transform = self.g4_transform
        if len(g4_transform) > 1:
            fatal(
                f"The volume named {self.name} of type {type(self).__name__} is not repeatable. "
                f"You may therefore only provide a single translation and/or rotation vector. "
            )
        self.g4_physical_volumes = [
            self._make_physical_volume(self.name, g4_transform[0])
        ]

    @requires_fatal("volume_manager")
    def _make_physical_volume(self, volume_name, g4_transform, copy_index=0):
        return g4.G4PVPlacement(
            g4_transform,
            self.g4_logical_volume,  # logical volume
            volume_name,  # volume name
            self.mother_g4_logical_volume,  # mother volume or None if World
            False,  # no boolean operation # FIXME for BooleanVolume ?
            copy_index,  # copy number
            self.volume_manager.simulation.check_volumes_overlap,
        )  # overlaps checking

    def create_changers(self):
        changers = super().create_changers()
        for dp in self.dynamic_params.values():
            if dp["extra_params"]["auto_changer"] is True:
                if "translation" in dp:
                    new_changer = VolumeTranslationChanger(
                        name=f"{self.name}_volume_translation_changer_{len(changers)}",
                        translations=dp["translation"],
                        attached_to=self,
                        simulation=self.simulation,
                        repetition_index=dp["extra_params"].pop("repetition_index", 0),
                    )
                    changers.append(new_changer)
                if "rotation" in dp:
                    new_changer = VolumeRotationChanger(
                        name=f"{self.name}_volume_rotation_changer_{len(changers)}",
                        rotations=dp["rotation"],
                        attached_to=self,
                        simulation=self.simulation,
                        repetition_index=dp["extra_params"].pop("repetition_index", 0),
                    )
                    changers.append(new_changer)
            else:
                warning(
                    f"You need to manually create a changer for dynamic parametrisation {dp} "
                    f"of volume '{self.name}'."
                )
        return changers

    # set physical properties in this (logical) volume
    # behind the scenes, this will create a region and associate this volume with it
    @requires_fatal("volume_manager")
    def set_production_cut(self, particle_name, value):
        self.volume_manager.simulation.physics_manager.set_production_cut(
            self.name, particle_name, value
        )

    @requires_fatal("volume_manager")
    def set_max_step_size(self, max_step_size, particles=None):
        self.volume_manager.simulation.physics_manager.set_max_step_size(
            self.name, max_step_size, particles=particles
        )

    @requires_fatal("volume_manager")
    def set_max_track_length(self, max_track_length, particles=None):
        self.volume_manager.simulation.physics_manager.set_max_track_length(
            self.name, max_track_length, particles=particles
        )

    @requires_fatal("volume_manager")
    def set_min_ekine(self, min_ekine, particles=None):
        self.volume_manager.simulation.physics_manager.set_min_ekine(
            self.name, min_ekine, particles=particles
        )

    @requires_fatal("volume_manager")
    def set_max_time(self, max_time, particles=None):
        self.volume_manager.simulation.physics_manager.set_max_time(
            self.name, max_time, particles=particles
        )

    @requires_fatal("volume_manager")
    def set_min_range(self, min_range, particles=None):
        self.volume_manager.simulation.physics_manager.set_min_range(
            self.name, min_range, particles=particles
        )

    @requires_fatal("volume_manager")
    def add_field(self, field: FieldBase):
        if self.field is not None:
            fatal(
                f"Volume '{self.name}' already has a field attached ('{self.field}'). "
                f"A volume can only have one field. Remove the existing field first."
            )
        existing = self.volume_manager.fields.get(field.name)
        if existing is not None and existing is not field:
            fatal(
                f"A field named '{field.name}' is already registered in the volume manager. "
                f"Field names must be unique, please choose a different name for this field."
            )
        self.field = field.name
        field.attached_to.append(self.name)
        self.volume_manager.fields[field.name] = field

    @requires_fatal("volume_manager")
    def set_track_structure_em_physics(self, track_structure_em_physics):
        self.volume_manager.simulation.physics_manager.set_track_structure_em_physics(
            self.name, track_structure_em_physics
        )


class RepeatableVolume(VolumeBase):
    def get_repetition_name_from_index(self, index):
        return f"{self.name}_rep_{index}"

    def get_repetition_index_from_name(self, name):
        suffix = re.findall(r"_rep_\d+", name)
        if len(suffix) != 1:
            fatal(
                f"Something went wrong while trying to determine the repetition index "
                f"from repetition name {name} in volume {self.name}."
            )
        else:
            suffix = suffix[0]
        return int(suffix.lstrip("rep_"))

    def construct_physical_volume(self):
        g4_transform = self.g4_transform
        if len(g4_transform) > 1:
            self.g4_physical_volumes = []  # reset list to empty
            for i, g4t in enumerate(g4_transform):
                self.g4_physical_volumes.append(
                    self._make_physical_volume(
                        self.get_repetition_name_from_index(i),
                        g4t,
                        copy_index=i,
                    ),
                )
        else:
            super().construct_physical_volume()

    def add_dynamic_parametrisation(self, repetition_index=0, **params):
        super().add_dynamic_parametrisation(repetition_index=repetition_index, **params)


class BooleanVolume(RepeatableVolume, solids.BooleanSolid):
    """
    Volume resulting from a boolean operation
    of the solids contained in two volumes.
    """


# Function to handle boolean operations on volumes
# They create a new volume object, but the actual g4_solid is only created when the volume's
# construct() method is invoked
def _make_boolean_volume(
    volume_1, volume_2, operation, translation=None, rotation=None, new_name=None
):
    name_joiners = {"intersect": "times", "add": "plus", "subtract": "minus"}
    if operation not in name_joiners.keys():
        fatal("Unknown boolean operation. ")
    if new_name is None:
        new_name = f"({volume_1.name}_{name_joiners[operation]}_{volume_2.name})"

    if rotation is None:
        rotation = Rotation.identity().as_matrix()
    if translation is None:
        translation = [0, 0, 0]

    new_volume = BooleanVolume(name=new_name, template=volume_1)
    # need to access the user_info dict directly because the property 'creator_volumes' is read-only
    new_volume.user_info["creator_volumes"] = [volume_1, volume_2]
    new_volume.rotation_boolean_operation = rotation
    new_volume.translation_boolean_operation = translation
    new_volume.operation = operation
    return new_volume


def intersect_volumes(
    volume_1, volume_2, translation=None, rotation=None, new_name=None
):
    """Creates a boolean representing the intersection of two volumes."""

    return _make_boolean_volume(
        volume_1,
        volume_2,
        "intersect",
        translation=translation,
        rotation=rotation,
        new_name=new_name,
    )


def unite_volumes(volume_1, volume_2, translation=None, rotation=None, new_name=None):
    """Creates a boolean representing the union of two volumes."""

    return _make_boolean_volume(
        volume_1,
        volume_2,
        "add",
        translation=translation,
        rotation=rotation,
        new_name=new_name,
    )


def subtract_volumes(
    volume_1, volume_2, translation=None, rotation=None, new_name=None
):
    """Creates a boolean representing the first volume minus the overlapping portion of the second volume."""

    return _make_boolean_volume(
        volume_1,
        volume_2,
        "subtract",
        translation=translation,
        rotation=rotation,
        new_name=new_name,
    )


# **** Specific CSG volumes ****
# They are defined by inheriting from the corresponding solid class
# Nothing else needs to be implemented here.


class BoxVolume(RepeatableVolume, solids.BoxSolid):
    # hints for IDE
    size: list[float]

    """
    Volume with a box shape.
    """


class HexagonVolume(RepeatableVolume, solids.HexagonSolid):
    """
    Volume with a hexagon shape.
    """


class ConsVolume(RepeatableVolume, solids.ConsSolid):
    """
    Volume with the shape of a cone or conical section.
    """


class PolyhedraVolume(RepeatableVolume, solids.PolyhedraSolid):
    """
    Volume with a polyhedral shape.
    """


class ExtrudedVolume(RepeatableVolume, solids.ExtrudedSolid):
    """
    Volume with the shape of a polygon extruded along z.
    """


class SphereVolume(RepeatableVolume, solids.SphereSolid):
    """
    Volume with a sphere or spherical shell shape.
    """


class EllipsoidVolume(RepeatableVolume, solids.EllipsoidSolid):
    """
    Volume with an ellipsoid shape.
    """


class TrapVolume(RepeatableVolume, solids.TrapSolid):
    """
    Volume with a generic trapezoidal shape.
    """


class TrdVolume(RepeatableVolume, solids.TrdSolid):
    """
    Volume with a symmetric trapezoidal shape.
    """


class TubsVolume(RepeatableVolume, solids.TubsSolid):

    # hints for IDE
    rmin: float
    rmax: float
    dz: float
    sphi: float
    dphi: float
    """
    Volume with a tube or cylindrical section shape.
    """


class TesselatedVolume(RepeatableVolume, solids.TesselatedSolid):
    """
    Volume based on a mesh volume by reading a mesh file.
    """


def repeat_lattice_translations(
    linear_repeat, translation, start="auto", offset=(0, 0, 0), offset_nb=1
):
    """
    Positions of the copies of a RepeatParametrisedVolume lattice (numpy array
    N x 3), in the order of the copy numbers of GateRepeatParameterisation.
    """
    rep = np.array(linear_repeat, dtype=int)
    t = np.array(translation, dtype=float).reshape(3)
    if isinstance(start, str) and start == "auto":
        start = -(rep - 1) * t / 2.0
    else:
        start = np.array(start, dtype=float)
    offset = np.array(offset, dtype=float).reshape(3)
    i, j, k = np.meshgrid(
        np.arange(rep[0]), np.arange(rep[1]), np.arange(rep[2]), indexing="ij"
    )
    ijk = np.stack([i.ravel(), j.ravel(), k.ravel()], axis=1)
    lattice = start + ijk * t
    return np.concatenate([lattice + of * offset for of in range(offset_nb)])


class RepeatParametrisedVolume(VolumeBase):
    """
    Volume created from another volume via translations.
    """

    user_info_defaults = {
        "linear_repeat": (
            [1, 1, 1],
            {"doc": "FIXME"},
        ),
        "repeated_volume_name": (
            None,
            {"doc": "Name of the repeated volume."},
        ),
        "offset": (
            [0, 0, 0],
            {"doc": "3 component vector or list."},
        ),
        "offset_nb": (1, {"doc": "FIXME"}),
        "start": ("auto", {"doc": "FIXME"}),
        "translations": (
            None,
            {
                "doc": "Explicit positions of the copies (list of 3-vectors, in the frame "
                "of the mother). If set, they replace the lattice: linear_repeat, start, "
                "translation, offset and offset_nb are not used. The rotation is applied "
                "to each copy around its own centre, the positions are not rotated "
                "(as for the lattice, the rotation is the one of the frame given to "
                "Geant4: the copy is turned by its inverse)."
            },
        ),
    }

    def __init__(self, repeated_volume=None, *args, **kwargs):
        # FIXME: This should probably be a user_info
        self.repeated_volume = repeated_volume
        if repeated_volume is not None:
            if "name" not in kwargs:
                kwargs["name"] = f"{repeated_volume.name}_param"
            kwargs["mother"] = repeated_volume.mother
        super().__init__(*args, **kwargs)
        if repeated_volume is not None:
            self.user_info["repeated_volume_name"] = repeated_volume.name
        # The physical volume of the repeated volume is not built (the
        # repetition replaces it), but only once this volume is part of the
        # simulation: see resolve_references, called by the volume manager.
        # (A repeater that is created but never added must not remove the
        # repeated volume from the geometry, #857.)
        self.g4_repeat_parametrisation = None

    def close(self):
        self.repeated_volume.close()
        super().close()

    def resolve_references(self):
        if self.repeated_volume is None:
            name = self.user_info["repeated_volume_name"]
            if name is None or name not in self.volume_manager.volumes:
                # not known yet: resolved at the next volume tree update
                return
            self.repeated_volume = self.volume_manager.volumes[name]
        self.repeated_volume.build_physical_volume = False

    def release_g4_references(self):
        super().release_g4_references()
        # FIXME: unsure. If not set to None, we get the following error:
        # "cannot pickle 'opengate_core.opengate_core.GateRepeatParameterisation' object"
        self.g4_repeat_parametrisation = None

    def __getstate__(self):
        return_dict = super().__getstate__()
        return_dict["g4_repeat_parametrisation"] = None
        return return_dict

    def construct(self):
        if self._is_constructed is False:
            # construct the repeated volume,
            # it will not construct the phys volume because that was disabled in init()
            self.repeated_volume.construct()
            # construct the physical volume of this repeat parametrised volume
            self.construct_physical_volume()
            self._is_constructed = True

    def construct_physical_volume(self):
        # check if the mother is the world
        if self.mother_g4_logical_volume is None:
            fatal(f"The mother of {self.name} cannot be the world.")

        self.create_repeat_parametrisation()

        # number of copies
        n = self.number_of_copies

        # (only daughter)
        # g4.EAxis.kUndefined => faster
        self.g4_physical_volumes.append(
            g4.G4PVParameterised(
                self.name,
                self.repeated_volume.g4_logical_volume,  # logical volume from the repeated volume
                self.mother_g4_logical_volume,
                g4.EAxis.kUndefined,
                n,
                self.g4_repeat_parametrisation,
                False,  # very slow if True
            )
        )

    @property
    def number_of_copies(self):
        if self.translations is not None:
            return len(self.translations)
        return (
            self.linear_repeat[0]
            * self.linear_repeat[1]
            * self.linear_repeat[2]
            * self.offset_nb
        )

    def copy_translations(self):
        """
        Positions of all the copies in the frame of the mother, in the order
        of the copy numbers (numpy array N x 3): the explicit translations if
        set, else the lattice (same order as GateRepeatParameterisation).
        """
        if self.translations is not None:
            return np.asarray(self.translations, dtype=float).reshape(-1, 3)
        return repeat_lattice_translations(
            self.linear_repeat,
            self.translation,
            self.start,
            self.offset,
            self.offset_nb,
        )

    def create_repeat_parametrisation(self):
        if self.start == "auto":
            self.start = [
                -(x - 1) * y / 2.0 for x, y in zip(self.linear_repeat, self.translation)
            ]
        # create parameterised
        keys = [
            "linear_repeat",
            "start",
            "translation",
            "rotation",
            "offset",
            "offset_nb",
        ]
        tr = None
        if self.translations is not None:
            tr = np.asarray(self.translations, dtype=float)
            if tr.ndim != 2 or tr.shape[1] != 3 or len(tr) == 0:
                fatal(
                    f"The translations of the volume '{self.name}' must be a non-empty "
                    f"list of 3-vectors, while its shape is {tr.shape}."
                )
        if self.number_of_repetitions > 1:
            fatal(
                f"The {type(self).name} volume named '{self.name}' has multiple translations/rotations, "
                f"but only one is allowed."
            )
        p = {}
        for k in keys:
            p[k] = getattr(self, k)
        if tr is not None:
            p["translations"] = tr.tolist()
        self.g4_repeat_parametrisation = g4.GateRepeatParameterisation()
        self.g4_repeat_parametrisation.SetUserInfo(p)


def _setter_hook_image(self, image):
    if image != self.image:
        self._itk_image = None
    return image


class ImageVolume(VolumeBase, solids.ImageSolid):
    """
    Store information about a voxelized volume
    """

    voxel_materials: List
    image: str
    dump_label_image: str
    visu_window: Optional[List[float]]

    user_info_defaults = {
        "voxel_materials": (
            [[-np.inf, np.inf, "G4_AIR"]],
            {
                "doc": "Lookup table from the image values to the materials: a list of "
                "[min, max, material_name], each one for the voxels with a value in "
                "the half-closed interval [min, max). The voxels outside all the "
                "intervals get the default material of the volume (``material``). "
                "The intervals must not overlap.",
            },
        ),
        "image": (
            "",
            {
                "doc": "Path to the image file",
                "is_input_file": True,
                "dynamic": True,
                "setter_hook": _setter_hook_image,
            },
        ),
        "dump_label_image": (
            None,
            {
                "doc": "Path at which the image containing material labels should be saved. "
                "Set to None to dump no image."
            },
        ),
        "visu_window": (
            None,
            {
                "doc": "Intensity window [min, max] of the image slices shown in the "
                "Qt visualisation, in the units of the image (e.g. HU for a CT): "
                "values below min are black, above max are white. "
                "If None, the window goes from the 0.5 to the 99.9 percentiles of "
                "the image intensities.",
            },
        ),
        "voxel_navigation": (
            "nested",
            {
                "doc": "How Geant4 navigates in the voxels. 'nested' (default): "
                "nested parameterisation, one step per voxel boundary. 'regular': "
                "G4PhantomParameterisation with the regular navigation, the "
                "consecutive voxels of the same material are crossed in one step "
                "(faster, e.g. for free-flight photons). With 'regular', the steps "
                "may cross several voxels: not for the actors that need one step "
                "per voxel. Not with a dynamic image.",
                "allowed_values": ("nested", "regular"),
            },
        ),
        "outside_threshold": (
            None,
            {
                "doc": "If set, the image volume has an 'outside': the voxels with a "
                "value (raw image value, e.g. HU for a CT) strictly below this "
                "threshold and connected to the border of the image (through "
                "voxels below the threshold, by their faces). The solid of the "
                "volume is then the union of the other voxels (GateImageMaskSolid), "
                "not the box of the image: the outside voxels belong to the mother "
                "volume (they get its material), and other volumes can be placed "
                "there, in the same world, without overlap. Any other mask (e.g. "
                "lungs connected to the outside by the airways): edit the image. "
                "Needs voxel_navigation 'regular'. None (default): the box.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # look up table MATERIAL -> LABEL
        self.material_to_label_lut = None

        # ITK images
        self._itk_image = None  # the input
        self.label_image = None  # image storing material labels
        # the outside voxels (numpy bool, z y x), with outside_threshold
        self.outside_mask = None
        # G4 references (additionally to those in base class)
        self.g4_physical_x = None
        self.g4_physical_y = None
        self.g4_physical_z = None
        self.g4_logical_x = None
        self.g4_logical_y = None
        self.g4_logical_z = None
        self.g4_voxel_param = None
        self.g4_vis_attributes_logical_slices = None

    def __getstate__(self):
        return_dict = super().__getstate__()
        return_dict["g4_physical_x"] = None
        return_dict["g4_physical_y"] = None
        return_dict["g4_physical_z"] = None
        return_dict["g4_logical_x"] = None
        return_dict["g4_logical_y"] = None
        return_dict["g4_logical_z"] = None
        return_dict["g4_voxel_param"] = None
        return_dict["g4_vis_attributes_logical_slices"] = None
        return_dict["outside_mask"] = None
        return_dict["slice_xy"] = None
        return_dict["slice_xz"] = None
        return_dict["slice_yz"] = None
        return return_dict

    def close(self):
        self.release_g4_references()
        super().close()

    def release_g4_references(self):
        self.g4_logical_x = None
        self.g4_logical_y = None
        self.g4_logical_z = None
        self.g4_physical_x = None
        self.g4_physical_y = None
        self.g4_physical_z = None
        self.g4_voxel_param = None
        self.g4_vis_attributes_logical_slices = None
        self.slice_xy = None
        self.slice_xz = None
        self.slice_yz = None

    @property
    def itk_image(self):
        if self._itk_image is None:
            if self.image:
                self._itk_image = self.load_input_image()
            else:
                warning(
                    f"The itk_image in {self.type_name} '{self.name}' is None. "
                    f"If this is unexpected, run my_image_volume.load_input_image() first, "
                    f"where my_image_volume is the variable name of the {self.type_name} in your script. "
                )
        return self._itk_image

    @itk_image.setter
    def itk_image(self, image):
        self._itk_image = image

    # @requires_fatal('itk_image')
    # FIXME: replace this property by function in opengate.image
    @property
    def size_pix(self):
        if self._itk_image is None:
            self.load_input_image()
        return np.array(itk.size(self._itk_image)).astype(int)

    # @requires_fatal('itk_image')
    # FIXME: replace this property by function in opengate.image
    @property
    def spacing(self):
        if self._itk_image is None:
            self.load_input_image()
        return np.array(self._itk_image.GetSpacing())

    # @requires_fatal("itk_image")
    @property
    def native_translation(self):
        # FIXME: some actors may need image-derived geometry information during
        # resolve_and_validate_config(). Revisit whether ImageVolume should offer
        # an explicit config-resolution step for input-image metadata, rather
        # than relying only on these lazy runtime-facing properties.
        if self.itk_image is not None:
            origin = np.array(self.itk_image.GetOrigin())
            spacing = np.array(self.itk_image.GetSpacing())
            size = np.array(self.itk_image.GetLargestPossibleRegion().GetSize())
            center = (size - 1.0) * spacing / 2.0
            return origin + Rotation.from_matrix(self.native_rotation).apply(center)
        else:
            return None

    # @requires_fatal("itk_image")
    @property
    def native_rotation(self):
        if self.itk_image is not None:
            return np.array(self.itk_image.GetDirection())
        else:
            return None

    def set_materials_from_voxelisation(self, labels_json):
        """
        Reads a JSON file containing label information and sets the voxel materials
        based on the data provided in the JSON file. The JSON file should contain a
        dictionary where each entry has a 'label' and 'material' field.

        The json file could have been generated with 'voxelize_geometry'

        Args:
            labels_json (str): Path to the JSON file containing label data.

        Raises:
            FileNotFoundError: If the specified JSON file cannot be found.
            json.JSONDecodeError: If the JSON file contains invalid JSON.

        Attributes:
            voxel_materials (list): A list where each entry is a list containing a
                                    label, the next label, and the corresponding material.
        """
        with open(labels_json) as f:
            labels = json.load(f)
        self.voxel_materials = [
            [l["label"], l["label"] + 1, l["material"]] for k, l in labels.items()
        ]

    @requires_fatal("volume_engine")
    def construct(self):
        self.material_to_label_lut = self.create_material_to_label_lut()
        # make sure the materials are created in Geant4
        for m in self.material_to_label_lut:
            self.volume_manager.find_or_build_material(m)
        self.itk_image = self.load_input_image()
        self.label_image = self.create_label_image()
        self.outside_mask = None
        if self.outside_threshold is not None:
            self.apply_outside_mask()
        if self.dump_label_image:
            self.save_label_image()
        # set attributes of the solid
        self.half_size_mm = 0.5 * self.size_pix * self.spacing
        self.half_spacing = 0.5 * self.spacing
        self.construct_material()
        if self.outside_mask is None:
            self.construct_solid()
        else:
            self.construct_mask_solid()
        # the slices are only displayed by the visualisation (not with an
        # outside: the mask solid is drawn as its box)
        if (
            self.simulation is not None
            and self.simulation.visu
            and self.outside_mask is None
        ):
            self.construct_slices()
        self.construct_logical_volume()
        self.apply_color_to_slices()
        self.g4_voxel_param = self.create_image_parametrisation()
        self.apply_color_to_voxels()
        self.construct_physical_volume()

    def compute_outside_mask(self, itk_image=None):
        """The outside voxels (numpy bool array, z y x): the voxels strictly
        below outside_threshold and connected (by the faces) to the border
        of the image."""
        from scipy.ndimage import label

        if itk_image is None:
            itk_image = self.itk_image
        below = itk.array_view_from_image(itk_image) < self.outside_threshold
        components, _ = label(below)  # 6-connectivity
        border = np.concatenate(
            [
                components[[0, -1], :, :].ravel(),
                components[:, [0, -1], :].ravel(),
                components[:, :, [0, -1]].ravel(),
            ]
        )
        border = np.unique(border[border > 0])
        return np.isin(components, border)

    def apply_outside_mask(self):
        """Compute the outside voxels, give them the material of the mother
        volume in the label image (they are never entered by the
        navigation, it is a safety), log what they were."""
        if self.voxel_navigation != "regular":
            fatal(
                f"Image volume '{self.name}': outside_threshold needs "
                f"voxel_navigation = 'regular' (it is '{self.voxel_navigation}')"
            )
        if any("image" in dp for dp in (self.dynamic_params or {}).values()):
            fatal(
                f"Image volume '{self.name}': outside_threshold cannot be used "
                f"with a dynamic image"
            )
        self.outside_mask = self.compute_outside_mask()
        mother = self.volume_manager.get_volume(self.mother)
        mother_material = getattr(mother, "material", None)
        if mother_material is None:
            fatal(
                f"Image volume '{self.name}': outside_threshold, cannot find the "
                f"material of the mother volume '{self.mother}'"
            )
        if mother_material not in self.material_to_label_lut:
            self.material_to_label_lut[mother_material] = len(
                self.material_to_label_lut
            )
            self.volume_manager.find_or_build_material(mother_material)
        labels = itk.array_view_from_image(self.label_image)
        label_to_material = {v: k for k, v in self.material_to_label_lut.items()}
        values, counts = np.unique(labels[self.outside_mask], return_counts=True)
        before = ", ".join(
            f"{label_to_material[v]} {c}" for v, c in zip(values, counts)
        )
        labels[self.outside_mask] = self.material_to_label_lut[mother_material]
        n = int(self.outside_mask.sum())
        logger.info(
            f"Image volume '{self.name}': {n} outside voxels "
            f"({100.0 * n / self.outside_mask.size:.1f} %), threshold "
            f"{self.outside_threshold}; their materials were: {before}; "
            f"now {mother_material} (the mother volume '{self.mother}')"
        )
        if n == self.outside_mask.size:
            fatal(f"Image volume '{self.name}': all the voxels are outside")

    def construct_mask_solid(self):
        from ..image import compute_outside_distance_map

        inside = ~self.outside_mask
        spacing = [float(s) for s in self.spacing]
        size = [int(s) for s in self.size_pix]
        self.g4_solid = g4.GateImageMaskSolid(self.name)
        self.g4_solid.SetMask(
            size,
            spacing,
            inside.astype(np.uint8),
            compute_outside_distance_map(inside, spacing),
        )

    def get_visu_window(self, image_array):
        if self.visu_window is not None:
            if len(self.visu_window) != 2 or self.visu_window[0] >= self.visu_window[1]:
                fatal(
                    f"The visu_window of the image volume '{self.name}' must be "
                    f"[min, max] with min < max, while it is {self.visu_window}"
                )
            return float(self.visu_window[0]), float(self.visu_window[1])
        # robust default: a few extreme voxels (e.g. metal in a CT) must not
        # squeeze all the other intensities into a few grey levels
        low, high = np.percentile(image_array, [0.5, 99.9])
        if high <= low:
            low, high = np.min(image_array), np.max(image_array)
        if high <= low:
            high = low + 1
        return float(low), float(high)

    def get_visu_slices(self, image_array):
        """The three middle slices (xy, xz, yz) of the image (numpy array, in
        z, y, x order), windowed in [0, 1] with visu_window."""
        low, high = self.get_visu_window(image_array)

        def window(s):
            s = np.clip((s.astype(np.float64) - low) / (high - low), 0, 1)
            return list(s.reshape(-1))

        nz, ny, nx = image_array.shape
        return (
            window(image_array[nz // 2, :, :]),
            window(image_array[:, ny // 2, :]),
            window(image_array[:, :, nx // 2]),
        )

    def construct_slices(self):
        image_array = itk.GetArrayFromImage(self.itk_image)
        self.slice_xy, self.slice_xz, self.slice_yz = self.get_visu_slices(image_array)
        image_dict = {
            "slice_xy": self.slice_xy,
            "slice_xz": self.slice_xz,
            "slice_yz": self.slice_yz,
        }
        self.g4_solid.SetSlices(image_dict)
        self.volume_manager.solid_with_texture_init.append(self.g4_solid)

    def construct_physical_volume(self):
        super().construct_physical_volume()

        if self.voxel_navigation == "regular":
            if len(self.g4_physical_volumes) != 1:
                fatal(
                    f"Image volume '{self.name}': voxel_navigation 'regular' "
                    f"needs a single placement of the image volume"
                )
            self.g4_voxel_param.Construct(
                self.name, self.g4_logical_volume, self.g4_physical_volumes[0], True
            )
            return

        self.g4_physical_y = g4.G4PVReplica(
            self.name + "_Y",
            self.g4_logical_y,
            self.g4_logical_volume,
            g4.EAxis.kYAxis,
            self.size_pix[1],  # nReplicas
            self.spacing[1],  # width
            0.0,
        )  # offset

        # param X
        self.g4_physical_x = g4.G4PVReplica(
            self.name + "_X",
            self.g4_logical_x,
            self.g4_logical_y,
            g4.EAxis.kXAxis,
            self.size_pix[0],
            self.spacing[0],
            0.0,
        )

        self.g4_physical_z = g4.G4PVParameterised(
            self.name + "_Z",
            self.g4_logical_z,
            self.g4_logical_x,
            g4.EAxis.kZAxis,  # g4.EAxis.kUndefined, ## FIXME ?
            self.size_pix[2],
            self.g4_voxel_param,
            False,
        )  # overlaps checking

    def construct_logical_volume(self):
        super().construct_logical_volume()
        # the replicas of the nested parameterisation (not used by the
        # regular navigation, see GateImageRegularParameterisation)
        if self.voxel_navigation == "nested":
            self.g4_logical_x = g4.G4LogicalVolume(
                self.g4_solid_x, self.g4_material, self.name + "_log_X"
            )
            self.g4_logical_y = g4.G4LogicalVolume(
                self.g4_solid_y, self.g4_material, self.name + "_log_Y"
            )
            self.g4_logical_z = g4.G4LogicalVolume(
                self.g4_solid_z, self.g4_material, self.name + "_log_Z"
            )
            self.g4_vis_attributes_logical_slices = g4.G4VisAttributes()
            self.g4_vis_attributes_logical_slices.SetVisibility(bool(False))
            self.g4_logical_x.SetVisAttributes(self.g4_vis_attributes_logical_slices)
            self.g4_logical_y.SetVisAttributes(self.g4_vis_attributes_logical_slices)
            self.g4_logical_z.SetVisAttributes(self.g4_vis_attributes_logical_slices)
        # the visualisation draws the image box and its slices (GateImageBox),
        # never the voxels: do not let Geant4 visit the (millions of) voxels
        # each time the scene is drawn, it makes the Qt viewer very slow
        self.g4_vis_attributes.SetDaughtersInvisible(True)
        self.g4_logical_volume.SetVisAttributes(self.g4_vis_attributes)

    def create_material_to_label_lut(self, material=None, voxel_materials=None):
        if voxel_materials is None:
            voxel_materials = self.voxel_materials
        if material is None:
            material = self.material
        # prepare a LUT from material name to label
        material_to_label_lut = {}
        material_to_label_lut[material] = 0  # initialize with label 0

        # sort voxel_materials according to lower bounds
        voxel_materials_sorted = sorted(voxel_materials, key=lambda x: x[0])

        lower_bounds = np.array([row[0] for row in voxel_materials_sorted])
        upper_bounds = np.array([row[1] for row in voxel_materials_sorted])
        if not (lower_bounds[1:] >= upper_bounds[:-1]).all():
            fatal(f"Overlapping intervals in voxel_materials of volume {self.name}.")

        # fill the LUT
        i = 1
        for row in voxel_materials_sorted:
            if row[2] not in material_to_label_lut:
                material_to_label_lut[row[2]] = i
                i += 1

        return material_to_label_lut

    def load_input_image(self, path=None):
        if path is None:
            path = self.image
            itk_image = itk.imread(ensure_filename_is_str(path))
            check_image_direction_is_identity(
                itk_image, f"the image volume '{self.name}' ({path})"
            )
            self.itk_image = itk_image
        else:
            itk_image = itk.imread(ensure_filename_is_str(path))
            check_image_direction_is_identity(
                itk_image, f"the image volume '{self.name}' ({path})"
            )
        return itk_image

    def create_attenuation_image(self, database, energy):
        # convert all materials to mu
        label_to_mu = {}
        mu_handler = g4.GateMaterialMuHandler.GetInstance(
            database, 200 * g4_units.MeV
        )  # max in MeV
        prod_cuts_table = g4.G4ProductionCutsTable.GetProductionCutsTable()
        for i in range(prod_cuts_table.GetTableSize()):
            couple = prod_cuts_table.GetMaterialCutsCouple(i)
            mat_name = str(couple.GetMaterial().GetName())
            label = self.material_to_label_lut[mat_name]
            mu = mu_handler.GetMu(couple, energy / g4_units.MeV)
            label_to_mu[label] = mu

        arr = itk.GetArrayViewFromImage(self.label_image)
        mu_arr = arr.copy().astype("float32")
        for label, mu in label_to_mu.items():
            mu_arr[mu_arr == label] = mu
        itk_mu_img = itk.GetImageFromArray(mu_arr)
        itk_mu_img.CopyInformation(self.itk_image)
        return itk_mu_img

    def create_label_image(self, itk_image=None):
        # read image
        if itk_image is None:
            if self.itk_image is None:
                self.itk_image = self.load_input_image()
            itk_image = self.itk_image

        if self.material_to_label_lut is None:
            self.material_to_label_lut = self.create_material_to_label_lut()

        # sort voxel_materials according to lower bounds
        voxel_materials_sorted = sorted(self.voxel_materials, key=lambda x: x[0])

        # find gaps in the voxels materials intervals
        # upper bounds that are not also lower bounds of the subsequent interval
        bins = [row[0] for row in voxel_materials_sorted]
        # additional bins are those where an upper interval boundary
        # does not correspond to the next lower interval boundary
        additional_bins = set([row[1] for row in voxel_materials_sorted]).difference(
            bins
        )
        bins.extend(additional_bins)
        labels = [self.material_to_label_lut[row[2]] for row in voxel_materials_sorted]
        labels.extend(
            len(additional_bins) * [0]
        )  # additional bins should have label 0,
        # i.e. the volume's standard material
        # np.digitize function requires bins in ascending order -> sort
        bins_sorted = []
        labels_sorted = [0]  # label 0 for voxel values below lowest interval
        for b, l in sorted(zip(bins, labels), key=lambda pair: pair[0]):
            bins_sorted.append(b)
            labels_sorted.append(l)

        # get numpy array view of input itk image
        input_image = itk.array_view_from_image(itk_image)

        label_image_arr = np.array(labels_sorted, dtype=np.ushort)[
            np.digitize(input_image, bins=bins_sorted)
        ]

        label_image = itk.image_from_array(label_image_arr)
        label_image.CopyInformation(itk_image)
        return label_image

    def create_image_parametrisation(self, label_image=None):
        if label_image is None:
            if self.label_image is None:
                self.label_image = self.create_label_image()
            label_image = self.label_image
        # initialize parametrisation
        if self.voxel_navigation == "regular":
            g4_voxel_param = g4.GateImageRegularParameterisation()
        else:
            g4_voxel_param = g4.GateImageNestedParameterisation()

        # send image to cpp size
        update_image_py_to_cpp(label_image, g4_voxel_param.cpp_edep_image, True)
        g4_voxel_param.initialize_image()
        g4_voxel_param.initialize_material(list(self.material_to_label_lut.keys()))

        return g4_voxel_param

    def update_label_image(self, label_image):
        """Needed for dynamic image parametrisation."""
        if self.voxel_navigation == "regular":
            fatal(
                f"Image volume '{self.name}': voxel_navigation 'regular' cannot be "
                f"used with a dynamic image"
            )
        # send image to cpp size
        update_image_py_to_cpp(label_image, self.g4_voxel_param.cpp_edep_image, True)
        self.g4_voxel_param.initialize_image()

    def save_label_image(self, path=None):
        # Resolve debug output paths through the simulation output directory so
        # split child simulations keep their auxiliary files local to the job.
        image_path = self.dump_label_image
        if path is None:
            if self.volume_manager is None:
                fatal(
                    f"Cannot save label image of ImageVolume {self.name}. "
                    f"Either provide a path or add the volume to the simulation. "
                )
            image_path = self.volume_manager.simulation.get_output_path(image_path)
            path = image_path.with_suffix(".json")
        elif self.volume_manager is not None:
            image_path = self.volume_manager.simulation.get_output_path(image_path)
            path = self.volume_manager.simulation.get_output_path(path)
        if self.label_image is None:
            self.create_label_image()

        self.label_image.SetOrigin(self.itk_image.GetOrigin())  # set origin as in input
        write_itk_image(self.label_image, str(image_path))
        with open(path, "w") as f:
            json.dump(self.material_to_label_lut, f)

        # re-compute image origin such that it is centered at 0
        self.label_image.SetOrigin(
            -(self.size_pix * self.spacing) / 2.0 + self.spacing / 2.0
        )

    def create_density_image(self):
        return create_density_img(self, self.volume_manager.material_database)

    def create_changers(self):
        # get the changers from the mother classes and append those specific to the ImageVolume class
        changers = super().create_changers()
        counter = 0
        for dp in self.dynamic_params.values():
            if dp["extra_params"]["auto_changer"] is True:
                if "image" in dp:
                    # Only create the serializable changer definition here.
                    # The heavy label-image LUT is rebuilt later in
                    # VolumeImageChanger.initialize().
                    new_changer = VolumeImageChanger(
                        name=f"{self.name}_volume_image_changer_{len(changers)}",
                        attached_to=self,
                        simulation=self.simulation,
                        images=dp["image"],
                    )
                    changers.append(new_changer)
                    counter += 1
            else:
                warning(
                    f"You need to manually create a changer for dynamic parametrisation {dp} "
                    f"of volume '{self.name}'."
                )
        if counter > 1:
            warning(
                f"You have provided multiple dynamic image parametrisation (4D image) "
                f"in the {type(self).__name__} named {self.name}. "
                f"Consider verifying if this is intentional. "
            )
        return changers

    def write_material_database(self, material_filename):
        if self.simulation is not None:
            material_filename = self.simulation.get_output_path(material_filename)
        # get all the materials names
        materials = [m[2] for m in self.voxel_materials]
        # Maintaining order while keeping unique
        unique_materials = list(dict.fromkeys(materials))
        write_material_database(self.simulation, unique_materials, material_filename)

    def write_label_to_material(self, labels_filename):
        if self.simulation is not None:
            labels_filename = self.simulation.get_output_path(labels_filename)
        with open(labels_filename, "w") as outfile:
            dump_json(self.voxel_materials, outfile, indent=4)

    def read_label_to_material(self, labels_filename):
        with open(labels_filename, "r") as infile:
            labels = json.load(infile)
        self.voxel_materials = labels

    def create_voxel_color_image(self):
        # Encode color for every voxel
        color = self.color

        # Format: RGBA en 32-bit (R, G, B, Alpha)
        color_value = (
            int(color[0] * 255) << 24  # R
            | int(color[1] * 255) << 16  # G
            | int(color[2] * 255) << 8  # B
            | int(color[3] * 255)  # Alpha
        )

        # Create new image with same size from original image
        color_image = itk.GetImageFromArray(
            np.full(
                itk.GetArrayFromImage(self.label_image).shape,
                color_value,
                dtype=np.uint32,
            )
        )
        color_image.CopyInformation(self.label_image)

        return color_image

    def apply_color_to_voxels(self):
        # Apply the ImageVolume colors to the voxel parameterization
        # by storing the color information in the parameterization.
        if self.g4_voxel_param is None:
            fatal(f"Voxel parametrization not initialized for {self.name}")

        # Create image of colors
        color_image = self.create_voxel_color_image()

        # Store the color in the parameterization
        if hasattr(self.g4_voxel_param, "SetColorImage"):
            update_image_py_to_cpp(color_image, self.g4_voxel_param.color_image, True)

    def apply_color_to_slices(self):
        # Apply color to visible slides
        self.g4_vis_attributes_logical_slices = g4.G4VisAttributes()
        self.g4_vis_attributes_logical_slices.SetColor(*self.color)
        self.g4_vis_attributes_logical_slices.SetVisibility(bool(self.color[3]))

        # apply to logical volumes
        self.g4_logical_x.SetVisAttributes(self.g4_vis_attributes_logical_slices)
        self.g4_logical_y.SetVisAttributes(self.g4_vis_attributes_logical_slices)
        self.g4_logical_z.SetVisAttributes(self.g4_vis_attributes_logical_slices)


# -----------------------------------------------------------------------------
# Added TetrahedralMesh volume support.
#
# MRCP-specific input parsing is kept private to this volume class, while mesh
# construction is delegated to opengate_core.
# -----------------------------------------------------------------------------
class TetrahedralMeshVolume(VolumeBase, solids.TetrahedralMeshEnvelopeSolid):
    """OpenGATE volume backed by a parameterised Geant4 tetrahedral mesh.

    The outer logical volume is a bounding box derived from the TetGen node
    coordinates. During construction, the C++ builder fills that logical
    volume with one parameterised daughter whose copies use individual
    ``G4Tet`` solids and region-specific materials.
    """

    user_info_defaults = {
        "pv_name": ("phantom_tetmesh", {"doc": "PV name used by builder"}),
        "check_overlaps": (False, {"doc": "Enable overlap checking"}),
        "default_material": ("G4_WATER", {"doc": "Fallback mesh material"}),
        "keep_regions": ([], {"doc": "Region IDs to keep"}),
        "verbose": (False, {"doc": "Print tetrahedral mesh construction details"}),
    }

    _element_symbols = (
        "",
        "H",
        "He",
        "Li",
        "Be",
        "B",
        "C",
        "N",
        "O",
        "F",
        "Ne",
        "Na",
        "Mg",
        "Al",
        "Si",
        "P",
        "S",
        "Cl",
        "Ar",
        "K",
        "Ca",
        "Sc",
        "Ti",
        "V",
        "Cr",
        "Mn",
        "Fe",
        "Co",
        "Ni",
        "Cu",
        "Zn",
        "Ga",
        "Ge",
        "As",
        "Se",
        "Br",
        "Kr",
        "Rb",
        "Sr",
        "Y",
        "Zr",
        "Nb",
        "Mo",
        "Tc",
        "Ru",
        "Rh",
        "Pd",
        "Ag",
        "Cd",
        "In",
        "Sn",
        "Sb",
        "Te",
        "I",
        "Xe",
        "Cs",
        "Ba",
        "La",
        "Ce",
        "Pr",
        "Nd",
        "Pm",
        "Sm",
        "Eu",
        "Gd",
        "Tb",
        "Dy",
        "Ho",
        "Er",
        "Tm",
        "Yb",
        "Lu",
        "Hf",
        "Ta",
        "W",
        "Re",
        "Os",
        "Ir",
        "Pt",
        "Au",
        "Hg",
        "Tl",
        "Pb",
        "Bi",
        "Po",
        "At",
        "Rn",
        "Fr",
        "Ra",
        "Ac",
        "Th",
        "Pa",
        "U",
        "Np",
        "Pu",
        "Am",
        "Cm",
        "Bk",
        "Cf",
        "Es",
        "Fm",
        "Md",
        "No",
        "Lr",
        "Rf",
        "Db",
        "Sg",
        "Bh",
        "Hs",
        "Mt",
        "Ds",
        "Rg",
        "Cn",
        "Nh",
        "Fl",
        "Mc",
        "Lv",
        "Ts",
        "Og",
    )
    _material_cache = {}

    @staticmethod
    def _parse_mrcp_material_file(material_file):
        """Parse MRCP material blocks and their region IDs."""
        definitions = {}
        region_to_name = {}
        current_name = None
        current_density = None
        current_fractions = {}

        def flush_material():
            nonlocal current_name, current_density, current_fractions
            if current_name is None:
                return
            total = sum(current_fractions.values())
            if current_density is None or current_density <= 0 or total <= 0:
                fatal(f"Invalid MRCP material '{current_name}' in {material_file}")
            definitions[current_name] = {
                "density_g_cm3": float(current_density),
                "zfrac": {
                    z: fraction / total for z, fraction in current_fractions.items()
                },
            }
            current_name = None
            current_density = None
            current_fractions = {}

        with open(material_file, "r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                if stripped.startswith("C"):
                    tokens = stripped.split()
                    flush_material()
                    if len(tokens) >= 3:
                        current_name = tokens[1]
                        try:
                            current_density = float(tokens[2])
                        except ValueError:
                            fatal(f"Invalid density at {material_file}:{line_number}")
                    continue
                if current_name is None:
                    fatal(
                        f"Material data before a header at {material_file}:{line_number}"
                    )
                tokens = stripped.split()
                if tokens[0].startswith("m") and tokens[0][1:].isdigit():
                    region_to_name[int(tokens[0][1:])] = current_name
                    if len(tokens) < 3:
                        continue
                    element_code, fraction_text = tokens[1], tokens[2]
                elif len(tokens) >= 2:
                    element_code, fraction_text = tokens[0], tokens[1]
                else:
                    fatal(f"Invalid composition at {material_file}:{line_number}")
                try:
                    atomic_number = int(element_code) // 1000
                    fraction = abs(float(fraction_text))
                except ValueError:
                    fatal(f"Invalid composition at {material_file}:{line_number}")
                if not 0 < atomic_number < len(TetrahedralMeshVolume._element_symbols):
                    fatal(f"Unsupported atomic number Z={atomic_number}")
                current_fractions[atomic_number] = (
                    current_fractions.get(atomic_number, 0.0) + fraction
                )
        flush_material()
        return definitions, region_to_name

    @classmethod
    def _ensure_custom_material_from_zfrac(cls, name, density_g_cm3, zfrac):
        """Build once and reuse a material from elemental mass fractions."""
        if name in cls._material_cache:
            return cls._material_cache[name]
        if density_g_cm3 <= 0 or density_g_cm3 > 30:
            fatal(f"Unreasonable density for '{name}': {density_g_cm3} g/cm3")
        material = g4.G4Material(
            name,
            float(density_g_cm3) * g4_units.g_cm3,
            len(zfrac),
            g4.kStateSolid,
            293.15 * g4_units.kelvin,
            g4_units.atmosphere,
        )
        nist = g4.G4NistManager.Instance()
        for atomic_number, fraction in sorted(zfrac.items()):
            element = nist.FindOrBuildElement(cls._element_symbols[int(atomic_number)])
            material.AddElement(element, float(fraction))
        cls._material_cache[name] = material
        return material

    @staticmethod
    def _parse_colour_dat(color_file):
        """Parse region RGBA entries used by tetrahedral visualization."""
        colors = {}
        if not color_file:
            return colors
        if not os.path.isfile(color_file):
            fatal(f"MRCP color file does not exist: {color_file}")
        with open(color_file, "r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                tokens = stripped.replace(",", " ").split()
                if len(tokens) < 4:
                    fatal(f"Invalid color entry at {color_file}:{line_number}")
                try:
                    key = int(tokens[0])
                    rgba = [float(value) for value in tokens[1:5]]
                except ValueError:
                    fatal(f"Invalid color entry at {color_file}:{line_number}")
                if len(rgba) == 3:
                    rgba.append(1.0)
                if any(value < 0.0 or value > 1.0 for value in rgba):
                    fatal(
                        f"RGBA values must be between 0 and 1 at {color_file}:{line_number}"
                    )
                colors[key] = (rgba, rgba[3] > 0.0)
        return colors

    def _build_region_dicts(self):
        """Build the region-to-material, RGBA, and visibility dictionaries."""

        material_definitions, region_to_name = self._parse_mrcp_material_file(
            self.material_file
        )
        colour_table = self._parse_colour_dat(self.color_file)

        # 3) Select the regions used by this volume.
        if self.keep_regions and len(self.keep_regions) > 0:
            selected_rids = [int(r) for r in self.keep_regions]
        else:
            selected_rids = sorted(region_to_name.keys())

        # 4) Build region-to-material, RGBA, and visibility mappings.
        region_to_material = {}
        region_to_rgba = {}
        region_visible = {}

        for rid in selected_rids:
            if rid not in region_to_name:
                # Missing regions are omitted and handled by the default
                # material in the C++ builder.
                continue

            material_name = region_to_name[rid]
            if material_name not in material_definitions:
                continue

            definition = material_definitions[material_name]

            region_to_material[int(rid)] = self._ensure_custom_material_from_zfrac(
                material_name,
                definition["density_g_cm3"],
                definition["zfrac"],
            )

            # Prefer a region-ID colour entry over a material-name entry.
            rgba_vis = None
            if int(rid) in colour_table:
                rgba_vis = colour_table[int(rid)]
            elif material_name in colour_table:
                rgba_vis = colour_table[material_name]

            if rgba_vis is None:
                rgba, vis = ([0.8, 0.8, 0.8, 1.0], True)
            else:
                rgba, vis = rgba_vis

            region_to_rgba[int(rid)] = list(rgba)
            region_visible[int(rid)] = bool(vis)

        return region_to_material, region_to_rgba, region_visible

    def construct(self):
        """Construct the envelope first, then populate it with the TetGen mesh."""

        if self._is_constructed:
            return

        # 1) Construct the outer bounding-box volume first.
        self.construct_material()
        self.construct_solid()
        self.construct_logical_volume()
        if self.build_physical_volume is True:
            self.construct_physical_volume()

        # 2) Build region-specific material and visualization dictionaries.
        region_to_material, region_to_rgba, region_visible = self._build_region_dicts()

        default_material = g4.G4NistManager.Instance().FindOrBuildMaterial(
            str(self.default_material), False
        )
        if default_material is None:
            fatal(f"Cannot build default material {self.default_material}")

        if self.verbose:
            print(
                f"[TetrahedralMeshVolume] name={self.name}, "
                f"envelope_material={self.material}, "
                f"default_material={default_material.GetName()}"
            )

        g4.build_mrcp_tetrahedral_mesh_from_tetgen(
            self.node_file,
            self.ele_file,
            self.g4_logical_volume,  # The empty envelope logical volume.
            region_to_material,
            region_to_rgba,
            region_visible,
            default_material,
            self.pv_name,
            bool(self.check_overlaps),
        )

        self._is_constructed = True


# End of added TetrahedralMesh volume support.


class ParallelWorldVolume(NodeMixin):
    def __init__(self, name, volume_manager):
        # VolumeBase.__init__(self, name)
        # NodeMixin.__init__(self)
        super().__init__()
        self.name = name
        self.volume_manager = volume_manager
        # the volume manager is guaranteed to have a volume_tree_root because it is created in __init__
        self.parent = self.volume_manager.volume_tree_root

        # it is attached to the parallel world engine, instead of the volume engine as other volumes
        self.parallel_world_engine = None

        self.g4_world_phys_vol = None
        self.g4_world_log_vol = None

    @property
    def world_volume(self):
        """A parallel world acts as its own world volume."""
        return self

    @property
    def g4_logical_volume(self):
        """Map the standard logical volume property to the parallel world's specific attribute."""
        return self.g4_world_log_vol

    @property
    def mother(self):
        """A parallel world is the root of its own geometry tree and has no mother."""
        return None

    def release_g4_references(self):
        self.g4_world_phys_vol = None
        self.g4_world_log_vol = None

    def close(self):
        self.release_g4_references()
        self.parallel_world_engine = None

    def __getstate__(self):
        return_dict = self.__dict__
        return_dict["g4_world_phys_vol"] = None
        return_dict["g4_world_log_vol"] = None
        return_dict["parallel_world_engine"] = None
        return return_dict

    @requires_fatal("parallel_world_engine")
    def construct(self):
        # get the physical volume through the parallel world engine
        # do not construct it
        self.g4_world_phys_vol = self.parallel_world_engine.GetWorld()
        self.g4_world_log_vol = self.g4_world_phys_vol.GetLogicalVolume()

    # need this dummy method because the parent attribute should not be updated
    def _update_node(self):
        pass


# inherit from NodeMixin turn the class into a tree node
class VolumeTreeRoot(NodeMixin):
    """Small class to provide a root for the volume tree."""

    def __init__(self, volume_manager) -> None:
        super().__init__()
        self.volume_manager = volume_manager
        self.name = "volume_tree_root"
        self.parent = None  # None means this is a tree root

    def __getstate__(self):
        return_dict = self.__dict__
        return_dict["volume_engine"] = None
        return return_dict


# The following lines make sure that all classes which
# inherit from the GateObject base class are processed upon importing opengate.
# In this way, all properties corresponding to the class's user_info dictionary
# will be created.
# This ensures, e.g., that auto-completion in interactive python consoles
# and code editors suggests the properties.
process_cls(VolumeBase)
process_cls(BooleanVolume)
process_cls(RepeatableVolume)
process_cls(BoxVolume)
process_cls(HexagonVolume)
process_cls(ConsVolume)
process_cls(PolyhedraVolume)
process_cls(ExtrudedVolume)
process_cls(SphereVolume)
process_cls(EllipsoidVolume)
process_cls(TrapVolume)
process_cls(TrdVolume)
process_cls(TubsVolume)
process_cls(RepeatParametrisedVolume)
process_cls(ImageVolume)
process_cls(TesselatedVolume)

# Added class processing for TetrahedralMeshVolume user properties.
process_cls(TetrahedralMeshVolume)
