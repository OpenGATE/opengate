import itk
import numpy as np
import opengate_core as g4
from anytree import RenderTree
from box import Box

import opengate as gate

from ..base import UserInfoValidatorBase, process_cls
from ..exception import fatal, warning
from ..utility import g4_units
from .actoroutput import ActorOutputBase
from .base import ActorBase


def generic_source_default_aa():
    """
    Defines the Angular Acceptance (AA) parameters for biasing.
    This controls which particle directions are accepted or rejected.
    Two main policies are available:
    - rejection: reject the particle if any check fails. SkipEvent or ZeroEnergy.
    - force direction: force the particle to be in a valid direction.
    """
    return Box(
        {
            # -----------------------------------------------------------------
            # --- Global Acceptance Policy ---
            # What to do when a particle's direction fails *any* enabled check.
            # - "ForceDirection": force the particle in a valid direction.
            # - "Rejection": if the direction is non-valid, reject the event with the skip_policy
            # - None or False: AA is not used
            "policy": None,
            # - "SkipEvents": rejection, discard the event and try again.
            # - "ZeroEnergy": rejection, keep the event, but set the particle's energy to 0.
            "skip_policy": "SkipEvents",
            "max_rejection": 10000,
            # -----------------------------------------------------------------
            # --- Target Volumes ---
            # The volume(s) that all checks are relative to.
            "target_volumes": [],
            # -----------------------------------------------------------------
            # -----------------------------------------------------------------
            # --- Biasing Checks (can be combined) ---
            # You can enable one or both of these. If both are enabled,
            # the direction must pass *both* checks to be accepted.
            # 1. Intersection Check
            "enable_intersection_check": False,
            # 2. Angle Check
            "enable_angle_check": False,
            # -----------------------------------------------------------------
            # --- Parameters for Angle Check ---
            # The "ideal" vector to compare the particle's direction against.
            "angle_check_reference_vector": [0, 0, 1],
            # --- Proximity-Based Tolerance Logic ---
            # The cutoff distance: when the particle is closer than this, the max angle is given
            # by 'angle_tolerance_proximal' and not by 'angle_tolerance_max'
            # (only with policies 'SkipEvents' or 'ZeroEnergy'
            "angle_check_proximity_distance": 0 * g4_units.cm,
            # The tolerance to use *within* the proximity_distance
            # (e.g., any direction "generally towards" the volume is fine).
            "angle_tolerance_proximal": 90 * g4_units.deg,
            # The strict tolerance to use *outside* the proximity_distance.
            "angle_tolerance_min": 0 * g4_units.deg,
            "angle_tolerance_max": 6 * g4_units.deg,
            # -----------------------------------------------------------------
            # --- Sampling of the direction (policy "ForceDirection" only) ---
            # u = 1 - cos(theta), theta: the angle to the reference vector,
            # between angle_tolerance_min and angle_tolerance_max.
            # - "uniform": u uniform (isotropic in the cone), constant weight
            # - "log": pdf of u ~ 1 / (u + u0), u0 = 1 - cos(angle_sampling_scale):
            #   more directions near the reference vector; the weight of each
            #   particle is corrected, (u + u0) L / 2, bounded (max at
            #   angle_tolerance_max)
            "angle_sampling": "uniform",
            "angle_sampling_scale": 5 * g4_units.deg,
        }
    )


class AngularAcceptanceValidator(UserInfoValidatorBase):
    """Validates the 'angular_acceptance' Box."""

    __schema__ = set(generic_source_default_aa().keys())

    def validate(self, parent_obj, attr_name: str, parent_context: str = None):
        context_name = super().validate(parent_obj, attr_name, parent_context)
        b = getattr(parent_obj, attr_name)
        if b.policy is False:
            b.policy = None
        # check policy
        valid_policies = [None, "ForceDirection", "Rejection"]
        if b.policy not in valid_policies:
            fatal(
                f"In {context_name}: '{b.policy}' is not a valid policy. Must be one of {valid_policies}."
            )
        # check policy
        valid_skip_policies = ["SkipEvents", "ZeroEnergy"]
        if b.skip_policy not in valid_skip_policies:
            fatal(
                f"In {context_name}: '{b.skip_policy}' is not a valid policy. Must be one of {valid_skip_policies}."
            )
        # check the sampling of the direction (absent from the configurations
        # saved before this option, e.g. SPECT config json: the defaults)
        default_aa = generic_source_default_aa()
        for k in ("angle_sampling", "angle_sampling_scale"):
            if k not in b:
                b[k] = default_aa[k]
        valid_samplings = ["uniform", "log"]
        if b.angle_sampling not in valid_samplings:
            fatal(
                f"In {context_name}: '{b.angle_sampling}' is not a valid angle_sampling. Must be one of {valid_samplings}."
            )
        if b.angle_sampling == "log" and b.angle_sampling_scale <= 0:
            fatal(f"In {context_name}: 'angle_sampling_scale' must be positive.")
        # check normal vector
        if b.enable_angle_check:
            if len(b.angle_check_reference_vector) != 3:
                fatal(f"In {context_name}: 'normal_vector' must be a 3-vector.")
            if np.linalg.norm(b.angle_check_reference_vector) != 1:
                fatal(f"In {context_name}: 'normal_vector' must be a unit vector.")
        # if FD, angle_check is ignored
        if b.policy == "ForceDirection":
            if not b.enable_angle_check:
                fatal(
                    f"In {context_name}: 'enable_angle_check' must be True when policy is 'ForceDirection'."
                )
        if b.policy == "Rejection":
            if not b.enable_intersection_check and not b.enable_angle_check:
                fatal(
                    f"In {context_name}: at least one of 'enable_intersection_check' or 'enable_angle_check' "
                    f"must be True when policy is {b.policy}."
                )


def _setter_hook_particles(self, value):
    if isinstance(value, str):
        return [value]
    else:
        return list(value)


class GenericBiasingActorBase(ActorBase):
    """
    Actors based on the G4GenericBiasing class of GEANT4. This class provides tools to interact with GEANT4 processes
    during a simulation, allowing direct modification of process properties.
    """

    # hints for IDE
    bias_primary_only: bool
    bias_only_once: bool
    particles: list
    exclude_volumes: list
    weight_cutoff: float
    energy_cutoff: float

    user_info_defaults = {
        "bias_primary_only": (
            True,
            {
                "doc": "If true, the biasing mechanism is applied only to particles with a ParentID of 1",
            },
        ),
        "bias_only_once": (
            True,
            {
                "doc": "If true, the biasing mechanism is applied only once per particle history",
            },
        ),
        "particles": (
            [
                "all",
            ],
            {
                "doc": "Specifies the particles to split. The default value, all, includes all particles",
                "setter_hook": _setter_hook_particles,
            },
        ),
        "exclude_volumes": (
            [],
            {
                "doc": "A list of volumes where this actor's biasing is disabled, allowing particles to be tracked with normal, unbiased physics. ",
            },
        ),
        "weight_cutoff": (
            -1,
            {
                "doc": "if the particle weight become lower than this value, the particle is killed. "
            },
        ),
        "energy_cutoff": (
            0,
            {
                "doc": "if the particle energy become lower than this value, the particle is killed. "
            },
        ),
    }

    def initialize(self):
        super().initialize()

    def check_compatibility_with_generic_process(self):
        em_parameters = g4.G4EmParameters.Instance()
        if em_parameters.GeneralProcessActive():
            fatal(
                f"Biasing actors can only be used without GenericProcess. \n"
                f" use : sim.g4_commands_before_init.append('/process/em/UseGeneralProcess false')"
            )
            # note: we CANNOT turn it off now because the physics list is already initialized


class SplitProcessActorBase(GenericBiasingActorBase):
    """
    This actor  enables non-physics-based particle splitting (e.g., pure geometrical splitting) to introduce biasing
    into simulations. SplittingActorBase serves as a foundational class for particle splitting operations,
    with parameters for configuring the splitting behavior based on various conditions.
    """

    # hints for IDE
    splitting_factor: int

    user_info_defaults = {
        "splitting_factor": (
            1,
            {
                "doc": "Specifies the number of particles to generate each time the splitting mechanism is applied",
            },
        ),
    }


class BremsstrahlungSplittingActor(
    SplitProcessActorBase, g4.GateBremsstrahlungSplittingOptrActor
):
    """
    This splitting actor enables process-based splitting specifically for the Bremsstrahlung process. Each time a Brem
    process occurs, its behavior is modified by generating multiple secondary Brem scattering tracks
    (splitting factor) attached to the initial charged particle.

    This actor is not really needed as Geant4 already proposes this with:
    /process/em/setSecBiasing eBrem my_region 100 50 MeV
    But we use it as a test/example.
    """

    # hints for IDE
    processes: list

    user_info_defaults = {
        "processes": (
            ["eBrem"],
            {
                "doc": "Specifies the process split by this actor. This parameter is set to eBrem, as the actor is specifically developed for this process. It is recommended not to modify this setting.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        SplitProcessActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateBremsstrahlungSplittingOptrActor.__init__(self, {"name": self.name})

    def initialize(self):
        SplitProcessActorBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()


class GammaFreeFlightActor(GenericBiasingActorBase, g4.GateGammaFreeFlightOptrActor):
    """

    Warning: as a G4VBiasingOperator, the attachTo operation MUST be done
    1) before the StartSimulationAction and 2) for each thread
    So it is set in cpp Configure and ConfigureForWorker
    that is specifically called in engines.py
    in the register_sensitive_detectors function

    Also, PreUserTrackingAction is needed because StartTracking is not used in MT.
    """

    # hints for IDE
    processes: list
    particles: list

    # 'particles' is a user info (GenericBiasingActorBase): it must be
    # overridden here, not hidden by a class attribute (the user info property
    # would be lost, e.g. when the simulation is restored from a dictionary)
    user_info_defaults = {
        "particles": (
            [
                "gamma",
            ],
            {
                "doc": "For gamma free flight, only gamma is supported",
                "override": True,
                "read_only": True,
            },
        ),
    }

    # This biased actor DOES NOT work for GammaGeneralProc
    processes = ["compt", "phot", "conv", "Rayl"]

    def __init__(self, *args, **kwargs):
        GenericBiasingActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateGammaFreeFlightOptrActor.__init__(self, {"name": self.name})

    def initialize(self):
        GenericBiasingActorBase.initialize(self)
        if self.user_info.attached_to != "world":
            warning(
                f"GammaFreeFlightActor actors can only be attached to the world volume, "
                f"while it is '{self.user_info.attached_to}' for the actor '{self.name}'"
            )
        self.check_compatibility_with_generic_process()
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        g4.GateGammaFreeFlightOptrActor.StartSimulationAction(self)


class ActorOutputScatterSplittingFreeFlightActor(ActorOutputBase):
    """
    Some output statistics computed during ScatterSplittingFreeFlightActor
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # self.splitting_factor = kwargs.get("belongs_to").user_info.splitting_factor

        # predefine the split_info
        self.split_info = Box()
        self.split_info.nb_tracks = 0
        self.split_info.nb_tracks_with_free_flight = 0
        self.split_info.nb_compt_splits = 0
        self.split_info.nb_rayl_splits = 0
        self.split_info.nb_compt_tracks = 0
        self.split_info.nb_rayl_tracks = 0
        self.split_info.nb_killed_non_gamma_particles = 0
        self.split_info.nb_killed_gammas_compton_level = 0
        self.split_info.nb_killed_gammas_exiting = 0
        self.split_info.compton_splitting_factor = 1
        self.split_info.rayleigh_splitting_factor = 1

    def get_processed_output(
        self, infos, compton_splitting_factor, rayleigh_splitting_factor
    ):
        self.split_info.nb_tracks = infos["nb_tracks"]
        self.split_info.nb_tracks_with_free_flight = infos["nb_tracks_with_free_flight"]
        self.split_info.nb_compt_splits = infos["nb_compt_splits"]
        self.split_info.nb_rayl_splits = infos["nb_rayl_splits"]
        self.split_info.nb_compt_tracks = infos["nb_compt_tracks"]
        self.split_info.nb_rayl_tracks = infos["nb_rayl_tracks"]
        self.split_info.nb_killed_non_gamma_particles = infos[
            "nb_killed_non_gamma_particles"
        ]
        self.split_info.nb_killed_gammas_compton_level = infos[
            "nb_killed_gammas_compton_level"
        ]
        self.split_info.nb_killed_gammas_exiting = infos["nb_killed_gammas_exiting"]
        self.split_info.compton_splitting_factor = compton_splitting_factor
        self.split_info.rayleigh_splitting_factor = rayleigh_splitting_factor
        return self.split_info

    def __str__(self):
        s = ""
        for key, value in self.split_info.items():
            s += f"{key}: {value}\n"

        if (
            self.split_info.compton_splitting_factor > 0
            and self.split_info.nb_compt_splits > 0
        ):
            f = self.split_info.nb_compt_tracks / (
                self.split_info.nb_compt_splits
                * self.split_info.compton_splitting_factor
            )
            s += f"Fraction of FF compton: {f*100:.2f} %\n"

        if (
            self.split_info.rayleigh_splitting_factor > 0
            and self.split_info.nb_rayl_splits > 0
        ):
            f = self.split_info.nb_rayl_tracks / (
                self.split_info.nb_rayl_splits
                * self.split_info.rayleigh_splitting_factor
            )
            s += f"Fraction of FF rayleigh: {f*100:.2f} %\n"

        if self.split_info.nb_compt_tracks < 1 and self.split_info.nb_rayl_tracks < 1:
            f = 0
        else:
            f = self.split_info.nb_tracks_with_free_flight / (
                self.split_info.nb_compt_tracks + self.split_info.nb_rayl_tracks
            )
        s += f"Check split vs ff (should be 100): {f*100:.2f} %\n"
        return s


class ScatterSplittingFreeFlightActor(
    SplitProcessActorBase, g4.GateScatterSplittingFreeFlightOptrActor
):
    """
    Split Compton processes for gamma. The initial gamma is tracked until it goes out of the volume.
    Split gammas are tracked with free flight and Angular Acceptance
    """

    # hints for IDE
    processes: list
    particles: list
    max_compton_level: int
    compton_splitting_factor: int
    rayleigh_splitting_factor: int
    angular_acceptance: Box
    kill_interacting_in_volumes: list

    # user info
    user_info_defaults = {
        "max_compton_level": (
            10,
            {
                "doc": "Compton are split until this max level is reached (then the initial gamma is killed).",
            },
        ),
        "compton_splitting_factor": (
            -1,
            {
                "doc": "All Compton interactions will be split by this factor (if -1, set by splitting_factor).",
            },
        ),
        "rayleigh_splitting_factor": (
            -1,
            {
                "doc": "All Rayleigh interactions will be split by this factor (if -1, set by splitting_factor).",
            },
        ),
        "angular_acceptance": (
            generic_source_default_aa(),
            {
                "doc": "Scattered photon will be limited to an angular acceptance. Several methods available, see XXX",
            },
        ),
        "kill_interacting_in_volumes": (
            [],
            {
                "doc": "When a non-split particle enters one of those volumes, it is killed.",
            },
        ),
        "debug": (
            False,
            {"doc": "Print debug information during the stepping action of the actor."},
        ),
        "particles": (
            [
                "gamma",
            ],
            {
                "doc": "For scatter splitting free flight, only gamma is supported",
                "override": True,
                "read_only": True,
            },
        ),
    }

    # Do NOT work with GammaGeneralProc
    processes = ["compt", "phot", "conv", "Rayl"]

    user_output_config = {
        "info": {
            "actor_output_class": ActorOutputScatterSplittingFreeFlightActor,
        },
    }

    def __init__(self, *args, **kwargs):
        SplitProcessActorBase.__init__(self, *args, **kwargs)
        self.__initcpp__()
        self._aa_validator = AngularAcceptanceValidator()

    def __initcpp__(self):
        g4.GateScatterSplittingFreeFlightOptrActor.__init__(self, {"name": self.name})

    def __str__(self):
        s = self.user_output["info"].__str__()
        return s

    def initialize(self):
        SplitProcessActorBase.initialize(self)
        # FIXME: the world-attachment warning, GenericProcess compatibility
        # check, angular_acceptance validation, and the derived splitting-factor
        # defaults below are configuration-resolution concerns and should
        # probably move into resolve_and_validate_config().
        if self.user_info.attached_to != "world":
            warning(
                f"ScatterSplittingFreeFlightActor actors can only be attached to the world volume, "
                f"while it is '{self.user_info.attached_to}' for the actor '{self.name}'"
            )
        self.check_compatibility_with_generic_process()
        # Check the sub-parameters
        self._aa_validator.validate(self, "angular_acceptance")
        if self.user_info.compton_splitting_factor == -1:
            self.user_info.compton_splitting_factor = self.user_info.splitting_factor
        if self.user_info.rayleigh_splitting_factor == -1:
            self.user_info.rayleigh_splitting_factor = self.user_info.splitting_factor
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def EndSimulationAction(self):
        g4.GateScatterSplittingFreeFlightOptrActor.EndSimulationAction(self)
        self.user_output["info"].get_processed_output(
            self.GetBiasInformation(),
            self.user_info.compton_splitting_factor,
            self.user_info.rayleigh_splitting_factor,
        )


class ActorOutputLastVertexInteractionSplittingActor(ActorOutputBase):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.number_of_replayed_events = 0
        self.number_of_events = 0

    def get_processed_output(self):
        d = {}
        d["replayed_particles"] = self.number_of_replayed_events
        d["nb_events"] = self.number_of_events
        return d

    def __str__(self):
        s = ""
        for k, v in self.get_processed_output().items():
            s = k + ": " + str(v)
            s += "\n"
        return s


class LastVertexInteractionSplittingActor(
    ActorBase, g4.GateLastVertexInteractionSplittingActor
):
    """Specific VRT which do not use the generic biaising. This splitting actor proposes an interaction splitting at the last particle vertex before the exit
     of the biased volume.  This actor can be usefull for application where collimation are important,
    such as in medical LINAC (Linear Accelerator) simulations or radiation shielding.
    """

    # hints for IDE
    splitting_factor: int
    batch_size: int
    nb_of_max_batch_per_event: int

    user_info_defaults = {
        "splitting_factor": (
            1,
            {
                "doc": "Defines the number of particles exiting at each split process. Unlike other split actors, this splitting factor counts particles that actually exit, not just those generated.",
            },
        ),
        "batch_size": (
            1,
            {
                "doc": "Defines a batch of number of processes to regenerate. The optimal value depends on the collimation setup; for example, a batch_size of 10 works well for LINAC head configurations.",
            },
        ),
        "nb_of_max_batch_per_event": (
            500,
            {
                "doc": "Defines a maximum number of attempt to enable the particles to exit. Useful to avoid an important loss of time for extremely rare events",
            },
        ),
        "angular_acceptance": (
            generic_source_default_aa(),
            {
                "doc": "See generic source",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        # FIXME: Should rely on user_output_config and not call _add_user_output manually
        self._add_user_output(
            ActorOutputLastVertexInteractionSplittingActor, "last_vertex_output"
        )
        self.__initcpp__()
        self.list_of_volume_name = []

    def __initcpp__(self):
        g4.GateLastVertexInteractionSplittingActor.__init__(self, {"name": self.name})
        self.AddActions(
            {
                "BeginOfRunAction",
                "BeginOfEventAction",
                "PreUserTrackingAction",
                "SteppingAction",
                "PostUserTrackingAction",
                "EndOfEventAction",
                "EndOfRunAction",
                "EndSimulationAction",
            }
        )

    def initialize(self):
        ActorBase.initialize(self)
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()
        self.simulation.volume_manager.update_volume_tree_if_needed()
        volume_tree = self.simulation.volume_manager.get_volume_tree()
        dico_of_volume_tree = {}
        for pre, _, node in RenderTree(volume_tree):
            dico_of_volume_tree[str(node.name)] = node
        volume_name = self.user_info.attached_to
        while volume_name != "world":
            node = dico_of_volume_tree[volume_name]
            volume_name = node.mother
            self.list_of_volume_name.append(volume_name)
        self.fListOfVolumeAncestor = self.list_of_volume_name

    def EndSimulationAction(self):
        self.user_output.last_vertex_output.number_of_events = self.GetNumberOfEvents()
        self.user_output.last_vertex_output.number_of_replayed_events = (
            self.GetNumberOfReplayedEvents()
        )
        print("Number of replayed Events: ", self.GetNumberOfReplayedEvents())
        print("Number of killed particle:", self.GetNumberOfKilledParticles())

    def __str__(self):
        s = self.user_output["last_vertex_output"].__str__()
        return s

    def UncertaintyCalculation(self, N, uncertainty_file, file, squared_file):
        img = itk.imread(file)
        array = itk.GetArrayFromImage(img)

        squared_img = itk.imread(squared_file)
        squared_array = itk.GetArrayFromImage(squared_img)

        unc_dose_array = np.sqrt(1 / (N - 1) * (squared_array / N - (array / N) ** 2))
        unc_dose_array = unc_dose_array / (array / N)

        new_uncertainty_img = itk.GetImageFromArray(unc_dose_array)
        new_uncertainty_img.CopyInformation(img)
        itk.imwrite(new_uncertainty_img, uncertainty_file)

    def CorrectDoseUncertainty(self):
        # FIXME: This post-processing hook appears to be unused at the moment:
        # no current execution path calls it. Even if revived later, the
        # authority is awkward because a biasing actor rewrites outputs owned
        # by dose actors. The uncertainty post-processing should probably live
        # with the corresponding dose actor or actor output instead.
        actors = self.simulation.actor_manager.actors
        for key in actors.keys():
            actor = actors[key]
            if hasattr(actor, "dose_uncertainty"):
                N = self.user_output.last_vertex_output.number_of_events
                t_N = N - self.user_output.last_vertex_output.number_of_replayed_events
                if (
                    actor.dose_uncertainty.active == True
                    and actor.dose_squared.active == True
                ):
                    uncertainty_file = actor.edep_uncertainty.get_output_path(
                        which="merged"
                    )
                    file = actor.dose.get_output_path(which="merged")
                    squared_file = actor.dose_squared.get_output_path(which="merged")
                    self.UncertaintyCalculation(
                        t_N, uncertainty_file, file, squared_file
                    )
                elif (
                    actor.edep_uncertainty.active == True
                    and actor.edep_squared.active == True
                ):
                    uncertainty_file = actor.edep_uncertainty.get_output_path(
                        which="merged"
                    )
                    file = actor.edep.get_output_path(which="merged")
                    squared_file = actor.edep_squared.get_output_path(which="merged")
                    self.UncertaintyCalculation(
                        t_N, uncertainty_file, file, squared_file
                    )

    # def retrieveDoseActors(self):
    #     actors = self.simulation.actor_manager.actors
    #     VoxelDepositActorSubClasses = self.retrieveVoxelDepositActorSubClasses(gate.actors.doseactors.VoxelDepositActor)
    #     print(VoxelDepositActorSubClasses)
    #     for key in actors.keys():
    #         print(type(actors[key]))
    #         if type(actors[key]) in VoxelDepositActorSubClasses:
    #             print(actors[key])
    #
    #
    #
    # def retrieveVoxelDepositActorSubClasses(self,cls):
    #     result = []
    #     for sub in cls.__subclasses__():
    #         result.append(sub)
    #         result.extend(self.retrieveVoxelDepositActorSubClasses(sub))  # récursif
    #     return result


class VolumeEntrySplittingActor(ActorBase, g4.GateVolumeEntrySplittingActor):
    """
    Geometrical splitting at the entry of some volumes (not a Geant4 biasing
    operator: no change of the physics list is needed).

    The actor is attached to a volume that contains the split volumes (their
    mother, or the world). When a particle enters one of the split volumes
    (or one of their daughters) from outside of them, and if it is of a
    selected type and within the energy range, it is split into
    ``splitting_factor`` copies: the particle itself, with its weight divided
    by the splitting factor, and the other copies added as secondaries at the
    same point, same direction, energy, polarization and time, with the same
    weight. A particle that leaves the split volumes and enters them again is
    split again.

    The copies of one particle in one sensitive volume must not be added
    together by the digitizer: activate a ``SplitCopyIDAttribute``, give its
    name in ``copy_id_attribute``, add it to the attributes of the hits and
    set ``group_by_attribute`` of the adder (or readout) actor to this name.
    """

    # hints for IDE
    split_volumes: list
    splitting_factor: int
    particles: list
    min_energy: float
    max_energy: float
    copy_id_attribute: str

    user_info_defaults = {
        "split_volumes": (
            [],
            {
                "doc": "Names of the volumes at whose entry the particles are split "
                "(their daughters are included). The actor must be attached to a volume "
                "that contains them (e.g. their mother or the world).",
            },
        ),
        "splitting_factor": (
            1,
            {
                "doc": "Number of copies of a split particle (the particle itself included).",
            },
        ),
        "particles": (
            ["gamma"],
            {
                "doc": "Particles to split ('all' for all particles).",
                "setter_hook": _setter_hook_particles,
            },
        ),
        "min_energy": (
            0,
            {
                "doc": "Only the particles with an energy above this value are split.",
            },
        ),
        "max_energy": (
            float("inf"),
            {
                "doc": "Only the particles with an energy below this value are split.",
            },
        ),
        "copy_id_attribute": (
            "",
            {
                "doc": "Name of an active SplitCopyIDAttribute: the new copies are "
                "identified by it (empty: none).",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        self.number_of_split_particles = 0
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateVolumeEntrySplittingActor.__init__(self, self.user_info)
        self.AddActions(
            {"StartSimulationAction", "EndSimulationAction", "SteppingAction"}
        )

    def initialize(self):
        ActorBase.initialize(self)
        attached = (
            [self.attached_to]
            if isinstance(self.attached_to, str)
            else self.attached_to
        )
        for v in self.split_volumes:
            if v in attached:
                fatal(
                    f"VolumeEntrySplittingActor '{self.name}': the split volume '{v}' "
                    f"cannot be the attached volume (the entering steps are outside of it). "
                    f"Attach the actor to a volume that contains it (its mother, the world)."
                )
        self.InitializeUserInfo(self.user_info)
        self.InitializeCpp()

    def StartSimulationAction(self):
        g4.GateVolumeEntrySplittingActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        self.number_of_split_particles = self.GetNumberOfSplitParticles()


class VolumeExitCloningActor(ActorBase, g4.GateVolumeExitCloningActor):
    """
    Clones of the particles that exit a volume, moved by rigid transforms.

    The actor is attached to a volume (e.g. a patient). When a particle of a
    selected type, within the energy range, leaves this volume, one clone per
    transform is created as a secondary: clone k is the particle moved by the
    transform k (position R_k x + t_k, direction and polarization R_k d), with
    the weight of the particle times ``weights[k]``. The particle itself is
    then killed, unless ``keep_original`` is True.

    Each clone usually reaches its own copy of the detector, placed with the
    same transform (``R_k`` applied to its rotation, ``R_k p + t_k`` to its
    position). The particles leaving the volume are then used for several
    detector positions, or several detector designs, in one event. The copies
    must be far enough apart for a clone not to reach another copy, nor to come
    back into the attached volume (or use ``copy_id_attribute``, see below).

    With ``subsets`` (a list of lists of clone indices), the particles of event
    i are only cloned to the clones of subset i mod (number of subsets).

    With ``copy_id_attribute`` (the name of an active SplitCopyIDAttribute),
    each clone gets its own copy ID, and a particle with a non-zero copy ID is
    never cloned (a clone that comes back into the attached volume).

    With ``acceptance_boxes`` (one list of boxes per clone), clone k is only
    created if its straight line, from its position along its direction,
    meets one of its boxes (in the frame of the clone, i.e. after the
    transform): the clones that cannot reach a detector are not tracked. A
    box is a dict with ``center``, ``size`` (full lengths) and optionally
    ``rotation`` (3x3, box to world). Take the boxes a bit larger than the
    detectors: a clone that would reach a detector after a scatter in the air
    is lost (a small bias).

    With ``clone_at="step_start"``, the clones start at the start of the step
    that leaves the volume (the last interaction or volume change inside it)
    instead of the exit point: each clone flies this last segment again in its
    own region. Use it when a region holds something inside the hull of the
    attached volume (e.g. a part of a detector inside a convex envelope of the
    patient): the clones then cross it as the particle would have. The particle
    and its clones both sample the attenuation along this segment: keep the
    attached volume of low density there (air or vacuum).
    """

    # hints for IDE
    translations: list
    rotations: list
    weights: list
    subsets: list
    particles: list
    min_energy: float
    max_energy: float
    keep_original: bool
    clone_at: str
    copy_id_attribute: str
    acceptance_boxes: list

    user_info_defaults = {
        "translations": (
            [],
            {
                "doc": "Translation of each clone (one 3-vector per clone).",
            },
        ),
        "rotations": (
            None,
            {
                "doc": "Rotation of each clone (one 3x3 matrix per clone, applied "
                "before the translation). None: no rotation.",
            },
        ),
        "weights": (
            None,
            {
                "doc": "Weight factor of each clone. None: 1 for all.",
            },
        ),
        "subsets": (
            None,
            {
                "doc": "List of lists of clone indices: the particles of event i are only "
                "cloned to the subset i mod (number of subsets). None: all the clones.",
            },
        ),
        "particles": (
            ["gamma"],
            {
                "doc": "Particles to clone ('all' for all particles).",
                "setter_hook": _setter_hook_particles,
            },
        ),
        "min_energy": (
            0,
            {
                "doc": "Only the particles with an energy above this value are cloned.",
            },
        ),
        "max_energy": (
            float("inf"),
            {
                "doc": "Only the particles with an energy below this value are cloned.",
            },
        ),
        "keep_original": (
            False,
            {
                "doc": "If True, the cloned particle is not killed.",
            },
        ),
        "clone_at": (
            "exit",
            {
                "doc": "Start point of the clones: 'exit', where the particle leaves the "
                "volume, or 'step_start', the start of the step that leaves it (the clones "
                "fly this last segment again in their region).",
                "allowed_values": ("exit", "step_start"),
            },
        ),
        "copy_id_attribute": (
            "",
            {
                "doc": "Name of an active SplitCopyIDAttribute: the clones are identified "
                "by it and are never cloned again (empty: none).",
            },
        ),
        "acceptance_boxes": (
            None,
            {
                "doc": "One list of boxes per clone (dict: center, size, optional "
                "rotation), in the frame of the clone: the clone is created only if its "
                "straight line meets one of them. None: all the clones are created.",
            },
        ),
    }

    def __init__(self, *args, **kwargs):
        ActorBase.__init__(self, *args, **kwargs)
        self.number_of_cloned_particles = 0
        self.number_of_clones = 0
        self.number_of_rejected_clones = 0
        self.__initcpp__()

    def __initcpp__(self):
        g4.GateVolumeExitCloningActor.__init__(self, self.user_info)
        self.AddActions(
            {"StartSimulationAction", "EndSimulationAction", "SteppingAction"}
        )

    def initialize(self):
        ActorBase.initialize(self)
        n = len(self.translations)
        if n == 0:
            fatal(f"VolumeExitCloningActor '{self.name}': translations is empty.")
        rotations = self.rotations
        if rotations is None:
            rotations = [np.identity(3)] * n
        weights = self.weights
        if weights is None:
            weights = [1.0] * n
        if len(rotations) != n or len(weights) != n:
            fatal(
                f"VolumeExitCloningActor '{self.name}': translations ({n}), rotations "
                f"({len(rotations)}) and weights ({len(weights)}) must have the same length."
            )
        subsets = self.subsets if self.subsets is not None else []
        for s in subsets:
            for k in s:
                if not 0 <= int(k) < n:
                    fatal(
                        f"VolumeExitCloningActor '{self.name}': the clone index {k} "
                        f"of a subset is out of range (0 to {n - 1})."
                    )
        # the cpp side reads plain lists
        ui = dict(self.user_info)
        ui["translations"] = [
            list(np.asarray(t, dtype=float)) for t in self.translations
        ]
        ui["rotations_flat"] = [
            list(np.asarray(r, dtype=float).reshape(9)) for r in rotations
        ]
        ui["weights"] = [float(w) for w in weights]
        ui["subsets"] = [[float(k) for k in s] for s in subsets]
        ui["acceptance_boxes_flat"] = []
        if self.acceptance_boxes is not None:
            if len(self.acceptance_boxes) != n:
                fatal(
                    f"VolumeExitCloningActor '{self.name}': acceptance_boxes must have "
                    f"one list of boxes per clone ({n}), not {len(self.acceptance_boxes)}."
                )
            for boxes in self.acceptance_boxes:
                flat = []
                for b in boxes:
                    r = np.asarray(b.get("rotation", np.identity(3)), dtype=float)
                    flat += list(np.asarray(b["center"], dtype=float))
                    flat += list(r.reshape(9))
                    flat += list(np.asarray(b["size"], dtype=float) / 2)
                ui["acceptance_boxes_flat"].append([float(x) for x in flat])
        self.InitializeUserInfo(ui)
        self.InitializeCpp()

    def StartSimulationAction(self):
        g4.GateVolumeExitCloningActor.StartSimulationAction(self)

    def EndSimulationAction(self):
        self.number_of_cloned_particles = self.GetNumberOfClonedParticles()
        self.number_of_clones = self.GetNumberOfClones()
        self.number_of_rejected_clones = self.GetNumberOfRejectedClones()

    def recover_user_output(self, actor):
        # the counters of a run in a subprocess
        super().recover_user_output(actor)
        self.number_of_cloned_particles = actor.number_of_cloned_particles
        self.number_of_clones = actor.number_of_clones
        self.number_of_rejected_clones = actor.number_of_rejected_clones


process_cls(GenericBiasingActorBase)
process_cls(SplitProcessActorBase)
process_cls(BremsstrahlungSplittingActor)
process_cls(GammaFreeFlightActor)
process_cls(ActorOutputScatterSplittingFreeFlightActor)
process_cls(ScatterSplittingFreeFlightActor)
process_cls(LastVertexInteractionSplittingActor)
process_cls(ActorOutputLastVertexInteractionSplittingActor)
process_cls(VolumeEntrySplittingActor)
process_cls(VolumeExitCloningActor)
