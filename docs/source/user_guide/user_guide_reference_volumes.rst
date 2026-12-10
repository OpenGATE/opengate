.. _volumes-reference-label:

Details: Volumes
================

This section describes the different volumes available in GATE 10 and
their parameters.

.. _common_parameters:

Common parameters
-----------------

Some of the parameters are common to **all** volumes, while others are
specific to a certain type of volume. Given a volume ``vol``, use
``print(vol)`` to display the volume’s parameters and their default
values.

Common parameters are:

-  ``mother``: the name of the mother volume (``world`` by default) in
   the hierarchy of volumes. Volumes are always positioned with respect
   to the reference frame of the mother volume and therefore moves with
   the mother volume.
-  ``material``: the name of the material that composes the volume,
   e.g. ``G4_WATER``. See section :ref:`Materials <materials_section>`
-  ``translation``: list of 3 numerical values,
   e.g. ``[0, 2*cm, 3*mm]``. It defines the translation of the volume
   with respect to the reference frame of the mother volume. Note: the
   origin of the reference frame is always at the center of the shape in
   Geant4.
-  ``rotation``: a 3x3 rotation matrix. Rotation of the volume with
   respect to the mother volume. We advocate the use of
   ``scipy.spatial.transform.Rotation`` to manage the rotation matrix.
-  ``color``: a list of 4 values (Red, Green, Blue, Opacity) between 0
   and 1, e.g. ``[1, 0, 0, 0.5]`` or a string representing a Geant4 color name,
   including  ``"white"``, ``"grey"``, ``"gray"``,
   ``"black"``, ``"brown"``, ``"red"``, ``"green"``, ``"blue"``, ``"cyan"``,
   ``"magenta"``, or ``"yellow"``. Only used when visualization is on.
- ``style``: forced visualization style for this volume. Can be ``'solid'``,
   or ``'wireframe'``. Otherwise or not set, the volume will be displayed
   according to global visualization style. Only available with qt.

Image volume
------------

Description
~~~~~~~~~~~

An image volumes is essentially a box filled with a voxelized volumetric
(3D) image. The box containing the image behaves pretty much like a
:class:`opengate.geometry.volumes.BoxVolume`
and its size is automatically adjusted to match the size
of the input image. The image should be provided in a format readable by
the *itk* package and the path to the image file is set via the
parameter ``image``. In general, we advocate the use of the mhd/raw file
format, but other itk-compatible file formats can be used as well. The
image must be 3D, with any pixel type (float, int, char, etc.).

From the simulation point of view, a voxel is like a small box through
which particles need to be transported. Therefore, in order for
Gate/Geant4 to make use of the image, the image values need to be mapped
to materials to be associated with the corresponding voxel. To this end,
you need to provide a lookup table via the parameter
``voxel_materials``, which is a list of 3-item-lists, each defining a
value range (half-closed interval) and the material name to be used.
Take the following example:

.. code:: python

   import opengate as gate
   sim = gate.Simulation()
   patient = sim.add_volume("Image", name="patient")
   patient.image = "data/myimage.mhd"
   patient.mother = "world"
   patient.material = "G4_AIR"  # material used by default
   patient.voxel_materials = [
     # range format [)
     [-2000, -900, "G4_AIR"],
     [-900, -100, "Lung"],
     [-100, 0, "G4_ADIPOSE_TISSUE_ICRP"],
     [0, 300, "G4_TISSUE_SOFT_ICRP"],
     [300, 800, "G4_B-100_BONE"],
     [800, 6000, "G4_BONE_COMPACT_ICRU"],
   ]
   patient.dump_label_image = "labels.mhd"

In the example above, the material “Lung” will be assigned to every
voxel with a value between -900 and -100 (not including -100). Voxels
whose value does not fall into any of the intervals are considered to
contain the volume’s default material,
i.e. ``patient.material = "G4_AIR"`` in the example above. If a path is
provided as ``dump_label_image`` parameter of the image volume, an image
will be written to the provided path containing material labels. Label 0
stands for voxels to which the default material was assigned, and labels
greater than 1 represent all other materials, in ascending order of the
lower interval bounds provided in ``voxel_materials``. In the example
above, voxels with label 3 correspond to “G4_ADIPOSE_TISSUE_ICRP”,
voxels with label 4 correspond to “G4_TISSUE_SOFT_ICRP”, and so forth.
See test `test009 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/geometry>`_ as an example simulation using an Image volume.

.. _image-volume-voxel-navigation:

Voxel navigation
~~~~~~~~~~~~~~~~

By default (``voxel_navigation = "nested"``), the voxels are a nested
parameterisation: a particle makes one step per voxel boundary. With

.. code:: python

   patient.voxel_navigation = "regular"

the voxels are a ``G4PhantomParameterisation`` with the regular navigation of
Geant4: the consecutive voxels of the same material are crossed in one step,
the steps stop only where the material changes. It is faster when the
particles cross many voxels without interaction, for example the free-flight
photons (``GammaFreeFlightActor``): the attenuation is the same, with several
times fewer steps. Limits: a step may cross several voxels, so the actors that
need one step per voxel (energy deposited along the steps of charged
particles) are less precise; it cannot be used with a dynamic image, nor with
several placements of the image volume. The Geant4 process that splits the
energy of a step among the voxels it crosses (``G4ScoreSplittingProcess``) is
switched off: the opengate actors find the voxel themselves. See test154.

A close but different method is the region-oriented representation of
[Sarrut2008]_ (the "regionalized" image volume of Gate 6 and later): the voxels
are grouped into regions of the same material and a distance map gives the
distance to the next region boundary in one look-up. The regular navigation
reaches the same steps (one per material change) by walking the voxels
inside the Geant4 navigator, with no pre-computation.

.. [Sarrut2008] D. Sarrut and L. Guigues, "Region-oriented CT image
   representation for reducing computing time of Monte Carlo simulations",
   Medical Physics 35(4), 1452-1463, 2008.

.. _image-volume-outside:

Image volume with an outside
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The solid of an image volume is the box of the image: no other volume can
be placed in it, even where the image is only air. When volumes must come
close to the patient (e.g. the heads of a SPECT), they are often put in a
parallel world, which makes every step more expensive. With

.. code:: python

   patient.voxel_navigation = "regular"
   patient.outside_threshold = -900

the voxels strictly below the threshold (the raw values of the image, HU
for a CT) **and** connected to the border of the image (through such
voxels, by their faces) are "outside": the solid of the image volume is the
union of the other voxels (``GateImageMaskSolid``), a staircase that follows
the patient and the table. The outside voxels belong to the mother volume
(they get its material, logged with the number of outside voxels), and
other volumes can be placed there, in the same world, without overlap and
without a parallel world. A closed pocket below the threshold (e.g. gas in
the bowel) stays inside. Any other mask (e.g. lungs connected to the
outside by the airways): edit the image before (set the voxels to remove
below the threshold, or those to keep above it).

Choose the threshold below the values of all the low density materials
that touch the border of the image: they would become outside, i.e. the
material of the mother. For example the foam core of an imaging table
(about -980 to -850 HU in a CT) is connected to the border: with a
threshold of -700 it becomes air, and the attenuation under the table is
too low (a few % more counts in the heads that look through the table, in
a SPECT simulation). With a threshold close to the air (e.g. -980), set
the voxels that the other volumes cross to -1000 in the image (they must
be outside), and the small islands of noisy air to -1000 too (they would
add surfaces for nothing).

It needs ``voxel_navigation = "regular"`` (the steps in the voxels stop at
the surface of the solid), and the image cannot be dynamic. The actors
attached to the image volume score nothing in the outside voxels. The
Geant4 overlap check (``sim.check_volumes_overlap``) uses the real shape:
it reports a volume that contains an inside voxel. With moving volumes it
only sees the first position: check the others. See test155 (the solid)
and test156 (the same energy in volumes next to the image as with a
parallel world, in less time).

.. _image-volume-visualisation:

Visualisation
~~~~~~~~~~~~~

With the Qt visualisation (``sim.visu_type = "qt"``), an image volume is
displayed as its box and its three middle slices; the voxels are not drawn.
The intensity window of the slices is set with ``visu_window = [min, max]``,
in the units of the image: values below ``min`` are black, values above
``max`` are white. For example, for a CT in HU:

.. code:: python

   patient.visu_window = [-200, 800]

By default (``None``), the window goes from the 0.5 to the 99.9 percentiles of
the image values, so that a few extreme voxels (e.g. metal implants) do not
make the whole slice dark. With the VRML and GDML visualisations, the image
volume is displayed as a plain box. See the visualisation section of
:doc:`user_guide_reference_simulation` for the requirements.

The frame of reference of an Image is linked to the bounding box and
treated like other Geant4 volumes, i.e. by default, the center of the
image box is positioned at the origin of the mother volume’s frame of
reference. Important: Currently, the origin provided by the input image
(e.g. in the DICOM or mhd file) is ignored. If you want to place the
Image volume according to the origin and rotation provided by the input
image, you need to extract that information and set it via the
``translation`` and ``rotation`` parameters of the image volume. A
future version of Gate 10 might provide an option to do this
automatically. If you are motivated, you can implement that feature and
contribute it to the opengate package.

The direction matrix of the input image (the rotation or flip stored in
its header, e.g. ``TransformMatrix`` in a mhd file) is not supported
either: the voxels are always placed along the axes of the volume. To
avoid silently mirroring or rotating the geometry, the simulation stops
with an error if the image direction is not the identity. In that case,
resample the image to an identity direction first, or, if the voxels are
already stored in the expected order, simply reset the direction, for
example:

.. code:: python

   import itk
   import numpy as np

   img = itk.imread("ct.mhd")
   img.SetDirection(np.eye(3))
   itk.imwrite(img, "ct_identity.mhd")

There is a helper function ``HounsfieldUnit_to_material`` to create an
interval-material list that can be used as input to the
``voxel_materials`` parameter, specifically for CT images expressed in
Hounsfield Units:

.. code:: python

   import opengate as gate
   sim = gate.Simulation()
   gcm3 = gate.g4_units.g_cm3
   f1 = "PATH_TO_OPENGATE/tests/data/Schneider2000MaterialsTable.txt"
   f2 = "PATH_TO_OPENGATE/tests/data/Schneider2000DensitiesTable.txt"
   tol = 0.05 * gcm3
   voxel_materials, materials = gate.geometry.materials.HounsfieldUnit_to_material(sim, tol, f1, f2)

The function ``HounsfieldUnit_to_material`` returns two objects: 1) A
list of intervals and material names which can be used as parameter
``voxel_materials`` 2) A list of materials for other use

The input parameters of the function ``HounsfieldUnit_to_material`` are
1) An existing simulation (here ``sim``) 2) The density tolerance (in
g/cm3) 3) The path to a file containing a list of reference *materials*
4) The path to a file containing a list of reference *densities*

Examples of such files can be found in the ``opengate/tests/data``
folder. See test ``test009`` as example.

Reference
~~~~~~~~~

.. autoclass:: opengate.geometry.volumes.ImageVolume


CSG Volumes
-----------

Description
~~~~~~~~~~~

CSG volumes have a shape that can be analytically described and parametrised, such as a sphere, a cone, a box. GATE provides the CSG volumes implemented in Geant4. They can be repeated.

The ``ExtrudedVolume`` (``G4ExtrudedSolid``) is a polygon extruded along z. The polygon is a list of vertices (x, y), in order (either direction); it can be non-convex. By default there are two z sections, without offset and with scale 1: the volume is a right prism (Figure 1a), which Geant4 navigates with the planes of its sides (fast, above all when the polygon is convex). With more sections, the polygon can be shifted (``offsets``) and scaled (``scales``) at each section (Figure 1b).

.. code:: python

   cm = gate.g4_units.cm
   prism = sim.add_volume("ExtrudedVolume", "prism")
   prism.polygon = [[-4 * cm, -3 * cm], [-5 * cm, 1 * cm], [-2 * cm, 4 * cm],
                    [3 * cm, 3.5 * cm], [5 * cm, 0], [3 * cm, -3.5 * cm]]
   prism.z = [-3 * cm, 3 * cm]
   # optional: more sections, with an offset (x, y) and a scale for each
   # prism.z = [-3 * cm, 0, 3 * cm]
   # prism.offsets = [[0, 0], [1 * cm, 0], [0, 1 * cm]]
   # prism.scales = [1, 0.6, 0.9]

A typical use is a convex envelope around a CT image: the 2D convex hull of its non-air voxels, projected along z, extruded over the length of the image (Figure 1c). It is much closer to the patient than the bounding box of the image, e.g. as the volume whose exit triggers the cloning of the :class:`~.opengate.actors.biasingactors.VolumeExitCloningActor`.

.. image:: ../figures/extruded_volume.png
   :target: ../_images/extruded_volume.png
   :alt: ExtrudedVolume: sections, offsets, scales, and a convex envelope of a CT (click to enlarge)

**Figure 1.** ExtrudedVolume. (a) A polygon (orange) extruded between two z sections: a right prism. (b) Three sections, each with an offset and a scale of the polygon. (c) Top view of a CT slice (grey: non-air voxels, body and couch): the convex envelope (blue, 18 vertices, about a third of the area of the bounding box of the image, dashed). Click on the figure to enlarge it.

Reference
~~~~~~~~~

.. autoclass:: opengate.geometry.volumes.BoxVolume
.. autoclass:: opengate.geometry.volumes.HexagonVolume
.. autoclass:: opengate.geometry.volumes.ConsVolume
.. autoclass:: opengate.geometry.volumes.PolyhedraVolume
.. autoclass:: opengate.geometry.volumes.ExtrudedVolume
.. autoclass:: opengate.geometry.volumes.SphereVolume
.. autoclass:: opengate.geometry.volumes.TrapVolume
.. autoclass:: opengate.geometry.volumes.TrdVolume
.. autoclass:: opengate.geometry.volumes.TubsVolume


Tesselated (mesh) volumes
-------------------------

.. _description-tesselated-volume:

Description
~~~~~~~~~~~

It is possible to create a tessellated volume shape based on a mesh file:
STL, OBJ, OFF, CTK, … full list available at https://github.com/nschloe/meshio.

To create such a volume add a volume of type “Tesselated”. Please keep in mind,
that no material information is provided, it has to be specified by the user. A
Tesselated volume inherits the same basic options as other solids described
above such as translation or rotation. A basic example how to import a Standard
Triangle Language (STL) file into a geometry “MyTesselatedVolume” and assign
the material G4_WATER to it can be found below. In order to verify the correct
generation of the solid, one could look at the volume.

.. code:: python

   import opengate as gate
   sim = gate.Simulation()
   tes = sim.add_volume("Tesselated", name="MyTesselatedVolume")
   tes.material = "G4_WATER"
   tes.mother = "world"  # by default
   tes.file_name = "myTesselatedVolume.stl"
   tes.origin_at_cog = True  # by default
   #to read the volume of the generated solid
   print("volume: ",sim.volume_manager.get_volume(
           "MyTesselatedVolume"
       ).solid_info.cubic_volume)
   #an alternative way read the volume of the generated solid
   print("same volume: ",tes.solid_info.cubic_volume)

See test test067_tesselated_volume <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/geometry/test067_tesselated_volume.py>`_ for example.

.. _reference-1:

Reference
~~~~~~~~~

.. autoclass:: opengate.geometry.volumes.TesselatedVolume

Repeated volumes
----------------

Description
~~~~~~~~~~~

The first method, described in this section, is controlled via the
``translation`` and ``rotation`` parameters. To instruct Geant4 to
repeat a volume in multiple locations, it is sufficient to provide a
list of translation vectors to the volume parameter ``translation``.
Gate will make sure that a G4PhysicalVolume is created for each entry.
Consequently, the length of the list of translations determines the
number of copies. If only a single rotation matrix is provided as volume
parameter ``rotation``, this will be used for all copies. If each copies
requires a separate individual rotation, e.g. when repeating volume
around a circle, then the volume parameter ``rotation`` should receive a
list of rotation matrices. Obviously, the number of rotations and
translation should match.

Each volume copy corresponds to a G4PhysicalVolume in Geant4 with its
own unique name. Gate automatically generates this name. It can be
obtained from a given copy index (counting starts at 0) via the method

:py:meth:`opengate.geometry.volumes.RepeatableVolume.get_repetition_name_from_index`

. Or vice versa, the copy index can be obtained from the copy name via

:py:meth:`opengate.geometry.volumes.RepeatableVolume.get_repetition_index_from_name`

Gate comes with utility functions to generate translation and rotation
parameters for common types of volume repetitions - see below.

.. code:: python

   import opengate as gate
   from scipy.spatial.transform import Rotation

   cm = gate.g4_units.cm
   crystal = sim.add_volume("Box", "crystal")
   crystal.size = [1 * cm, 1 * cm, 1 * cm]
   crystal.material = "LYSO"
   m = Rotation.identity().as_matrix()
   crystal.translation = [[1 * cm, 0 * cm, 0],
                          [0.2 * cm, 2 * cm, 0],
                          [-0.2 * cm, 4 * cm, 0]]
   print(f"The crystal is repeated in {crystal.number_of_repetitions} locations. ")
   print(f"Specified by the following translation vectors: ")
   for i, t in enumrate(crystal.translation):
       print(f"Repetition {crystal.get_repetition_name_from_index(i)}: {t}. ")

In this example, the volume named ``crystal``, with the shape of a box,
a size of 1x1x1 cm3, and made of LYSO, is repeated in 3 positions. In
this example, only the translation is modified, the rotation is set to
the same default identity matrix.

There are utility functions that help you to generate lists of
translations and rotations. For example:

.. code:: python

   import opengate as gate
   mm = gate.g4_units.mm
   crystal = sim.add_volume("Box", "crystal")
   translations_grid = gate.geometry.utility.get_grid_repetition(size=[1, 4, 5], spacing=[0, 32.85 * mm, 32.85 * mm])
   crystal.translation = translations_grid
   # or
   detector = sim.add_volume("Box", "detector")
   translations_circle, rotations_circle = gate.geometry.utility.get_circular_repetition(number_of_repetitions=18, first_translation=[391.5 * mm, 0, 0], axis=[0, 0, 1])
   detector.translation = translations_circle
   detector.rotation = rotations_circle

To get help about the utility functions, do:

.. code:: python

   import opengate as gate
   help(gate.geometry.utility.get_grid_repetition)
   help(gate.geometry.utility.get_circular_repetition)

You can also have a look at the ``philipsvereos.py`` and
``siemensbiograph.py`` examples in the ``opengate/contrib/pet/`` folder.

You are obviously free to generate your own list of translations and
rotations to suit your needs and they do not need to be regularly spaced
and/or follow any spatial pattern such as a grid or ring. Just remember
that Geant4 does not allow volumes to overlap and make sure that
repetitions to not geometrically interfere (overlap) with each other.

Volume repetitions controlled via the ``translation`` and ``rotation``
parameter are a convenient and generic way to construct a “not too
large” number of repeated objects. In case of “many” repetitions, the
Geant4 tracking engine can become slow. In that case, it is better to
use parameterised volumes described in the next section. It is not easy
to quantify “not too many” repetitions. Based on our experience, a few
hundred is still acceptable, but you might want to check in your case.
Note that, if the volume contains sub-volumes (via their ``mother``
parameter, everything will be repeated, albeit in an optimized and
efficient way.

Reference
~~~~~~~~~

.. autofunction:: opengate.geometry.volumes.RepeatableVolume.get_repetition_name_from_index
.. autofunction:: opengate.geometry.volumes.RepeatableVolume.get_repetition_index_from_name

Repeat Parametrised Volumes
---------------------------

In some situations, the repeater concept explained in the previous
section is not sufficient and can be inefficient when the number of
repetitions is large. A specific example is a collimator for SPECT
imaging containing a large number of holes. :class:`opengate.geometry.volumes.RepeatParametrisedVolume`
is an alternative repeated volume type which suits this use case. See
this example:

.. code:: python

   import opengate as gate
   mm = gate.g4_units.mm
   crystal = sim.add_volume("Box", "crystal")
   param_vol = sim.add_volume("RepeatParametrised", f"my_param")
   param_vol.repeated_volume_name = "crystal"
   param_vol.translation = None
   param_vol.rotation = None
   size = [183, 235, 1]
   tr = [2.94449 * mm, 1.7 * mm, 0]
   param_vol.linear_repeat = size
   param_vol.translation = tr
   param_vol.start = [-(x - 1) * y / 2.0 for x, y in zip(size, tr)]
   param_vol.offset_nb = 1
   param_vol.offset = [0, 0, 0]

Note that the RepeatParametrisedVolume is still partly work in progress.
The user guide on this will soon be updated and extended.

.. code:: python

   param = sim.add_volume("RepeatParametrised", f"my_param")
   param.repeated_volume_name = "crystal"
   param.translation = None
   param.rotation = None
   size = [183, 235, 1]
   tr = [2.94449 * mm, 1.7 * mm, 0]
   param.linear_repeat = size
   param.translation = tr
   param.start = [-(x - 1) * y / 2.0 for x, y in zip(size, tr)]
   param.offset_nb = 1
   param.offset = [0, 0, 0]

Instead of the lattice, the positions of the copies can be given
explicitly with ``translations`` (a list of 3-vectors, in the frame of the
mother); ``linear_repeat``, ``start``, ``translation``, ``offset`` and
``offset_nb`` are then not used. The ``rotation`` is applied to each copy
around its own centre, the positions are not rotated. Note that this
rotation is the one of the frame given to Geant4: the copy is turned by
its inverse. To rotate a whole lattice, rotate the positions as well and
give the inverse rotation, as done for the GE NM670 collimator
(``rotate_collimator_holes`` in ``opengate.contrib.spect.ge_discovery_nm670``).

When ``sim.check_volumes_overlap`` is True (the default), each copy of a
parametrised volume is checked against its mother and against all the
other copies, so the cost of the check grows with the square of the
number of copies. Parametrised volumes with more than
``sim.check_volumes_overlap_max_copies`` copies (100 by default) are not
checked, with an info message. To check a large parametrised volume, for
example a collimator with thousands of holes, increase this value
(be patient: about 1 s for 100 copies, 10 s for 300), or check
once with a smaller ``linear_repeat``.


Reference
~~~~~~~~~

.. autoclass:: opengate.geometry.volumes.RepeatParametrisedVolume

.. _boolean_vol:

Boolean volumes
---------------

.. _description-3:

Description
~~~~~~~~~~~

Geant4 provides a mechanism to combine volumetric shapes (Solids in
Geant4) into new ones via boolean operations, i.e. ``union``,
``intersection``, and ``subtraction``. In GATE, the details of this
mechanism are taken care of under the hood and the user can directly
combine compatible volumes. For example:

.. code:: python

   import opengate as gate
   from scipy.spatial.transform import Rotation

   sim = gate.Simulation()
   cm = gate.g4_units.cm
   b = gate.geometry.volumes.BoxVolume(name="box")
   b.size = [10 * cm, 10 * cm, 10 * cm]
   s = gate.geometry.volumes.SphereVolume(name="sph")
   s.rmax = 5 * cm
   t = gate.geometry.volumes.TubsVolume(name="t")
   t.rmin = 0
   t.rmax = 2 * cm
   t.dz = 15 * cm

   combined_b_s = gate.geometry.volumes.unite_volumes(b, s, translation=[0, 1 * cm, 5 * cm])
   final_vol = gate.geometry.volumes.subtract_volumes(combined_b_s, t, rotation=Rotation.from_euler("x", 3, degrees=True).as_matrix())

   final_vol.translation = [5 * cm, 5 * cm, 5 * cm]
   final_vol.mother = "world"
   final_vol.material = "G4_WATER"
   sim.add_volume(final_vol)

The keyword arguments ``translation`` and ``rotation`` specify how the
second shape is translated and rotated, respectively, with respect to
the first shape prior to the boolean operation. The absolute placement
in space in the simulation is irrelevant for this. On the other hand,
the line ``final_vol.translation = [5 * cm, 5 * cm, 5 * cm]`` simply
refers to the :ref:`common parameter <common_parameters>` which
specifies the placement of the final volume in space with respect to its
mother, in this case the world volume.

Only the finally resulting volume ``final_vol`` is actually added to the
simulation while the others are only created as intermediate steps of
the contruction.

Note that not all volumes are compatible with boolean operations. For
example, image volumes cannot be combined. You will receive an error
message when trying to apply booelan operations to incompatible volumes.

Boolean operations are a great tool to build complex shapes. The
phantoms in ``opengate.contrib.phantoms`` are good examples. Also have a
look at `test016 <https://github.com/OpenGATE/opengate/blob/master/opengate/tests/src/geometry/test016_bool_volumes.py>`_ . Be aware, however, that the Geant4 user guide warns
that very extensive use of boolean operations can slow down particle
tracking speed.

.. _reference-2:

Reference
~~~~~~~~~

.. autoclass:: opengate.geometry.volumes.BooleanVolume
.. autofunction:: opengate.geometry.volumes.unite_volumes
.. autofunction:: opengate.geometry.volumes.subtract_volumes
.. autofunction:: opengate.geometry.volumes.intersect_volumes
