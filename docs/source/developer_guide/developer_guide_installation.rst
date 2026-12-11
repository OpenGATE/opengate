Installation for developers
===========================

The source code is divided into two main modules, one in C++, the second
in Python. The first module is used to access the Geant4 engine and for
the tasks that demand speed during the run of a simulation. The second
module manages user interface (the way an user create a simulation) and
most tasks performed at initialization (before the run).

-  ``opengate_core`` (C++) contains C++ Geant4 bindings and a C++
   library that uses Geant4. The two components form a single Python
   module called ``opengate_core`` that can interact with Geant4 library
   and expose to Python functions and classes. Sources:
   `opengate_core <https://github.com/OpenGATE/opengate/tree/master/core>`__
-  ``opengate`` (Python) is the main Python module that form the
   interface to the user. Sources:
   `opengate <https://github.com/OpenGATE/opengate/tree/master/opengate>`__

Virtual environment
-------------------

.. tip:: It is highly, highly, *highly* recommended to create a Python environment prior to the installation.

.. code:: bash

     python3 -m venv opengate_env
     source opengate_env/bin/activate

You can also select a specific Python version:

.. code:: bash

     python3.11 -m venv opengate_env

Then upgrade ``pip`` in the activated environment:

.. code:: bash

     python3 -m pip install --upgrade pip

Make sure that the selected ``python3`` executable is one of the supported versions.

Note: A virtual environment inherits the interpreter it was created from.
To avoid this issue, consider using a Python package and project manager such as `uv <https://docs.astral.sh/uv/>`_ or `pixi <https://pixi.prefix.dev/latest/>`_ for creating environments because it makes it easy to manage distinct Python versions.

Prepare the installation
------------------------

To **develop** in GATE 10, you need 1) to compile and create the
``opengate_core`` subpackage (this is the hardest part) and 2) install
the main ``opengate`` package (Python only, fast and easy).

First, be sure to have git-lfs installed on your computer.
Then clone the unique repository that contains both packages:

.. code:: bash

   git clone --recurse-submodules https://github.com/OpenGATE/opengate

:warning: When you update, the data for the tests must also be updated,
  use : ``git submodule update --init --recursive``. This also updates the
  included subpackages (pybind11, etc).

The subpackage ``opengate_core`` depends on the ITK and Geant4
libraries. Therefore, you first need to download and compile both
`Geant4 <https://geant4.web.cern.ch>`__ and `ITK <https://itk.org>`__.
Note: In the user install, this step is not necessary because Geant4 and
ITK are shipped pre-compiled via pip.

STEP 1 - Geant4 and Qt
----------------------

Installing QT is optional. Currently, QT visualisation is not working on
all architectures.

If you wish to use QT, you must install qt6 **before** installing Geant4
so that Geant4 can find the correct qt lib.

For **Geant4**, you need to compile with the following options:

.. code:: bash

   git clone --branch v11.4.3 https://github.com/Geant4/geant4.git --depth 1
   mkdir geant4.11-build
   cd geant4.11-build
   cmake -DCMAKE_CXX_FLAGS=-std=c++17 \
         -DGEANT4_INSTALL_DATA=ON \
         -DGEANT4_INSTALL_DATADIR=$HOME/software/geant4/data \
         -DGEANT4_USE_QT=ON \
         -DGEANT4_USE_OPENGL_X11=ON \
         -DGEANT4_USE_QT_QT6=ON \
         -DGEANT4_BUILD_MULTITHREADED=ON \
         -DGEANT4_BUILD_TLS_MODEL=global-dynamic \
         ../geant4
   make -j 32

Change the QT flags (GEANT4_USE_QT and DGEANT4_USE_OPENGL_X11) to OFF if you did not install QT.

:note: The option GEANT4_BUILD_TLS_MODEL is preferable if you use Linux.
  It will avoid the `TLS problem <#step-5-before-running>`_ but it slows
  your simulation by about 10%:

:warning: since November 2026, `Geant4
  v11.4.3 <https://geant4.web.cern.ch/download/11.4.3.html>`__ is needed.

STEP 2 - ITK
------------

For **ITK**, you need to compile with the following options (v5.4.4 is the
version used to build the wheels):

.. code:: bash

   git clone --branch v5.4.4 https://github.com/InsightSoftwareConsortium/ITK.git --depth 1
   mkdir itk-build
   cd itk-build
   cmake -DCMAKE_CXX_STANDARD=17 \
         -DBUILD_TESTING=OFF \
         ../ITK
   make -j 32

:note: with GCC 15 or newer (C23 by default), the MINC library included in
  ITK does not compile (``too many arguments to function 'handlerProc'``).
  Add ``-DCMAKE_C_FLAGS=-std=gnu11`` to the cmake command.

STEP 3 - ``opengate_core`` module (cpp bindings)
------------------------------------------------

Once it is done, you can compile ``opengate_core``.

.. code:: bash

   cd <path-to-opengate>/core
   export CMAKE_PREFIX_PATH=<path-to>/geant4.11-build/:<path-to>/itk-build/:${CMAKE_PREFIX_PATH}
   python -m pip install -v -e .

The pip install will run cmake, compile the sources and create the
module. If you are curious you can have a look the compilation folder in
the ``build/`` folder.

With Windows, change the `:` with `;` (https://cmake.org/cmake/help/latest/envvar/CMAKE_PREFIX_PATH.html)

.. code:: bash

   set CMAKE_PREFIX_PATH=<path-to>/geant4.11-build/;<path-to>/itk-build/:${CMAKE_PREFIX_PATH}

STEP 4 - ``opengate`` module (python)
-------------------------------------

The second part is easier : just go in the main folder and pip install:

.. code:: bash

   cd <path-to-opengate>
   python -m pip install -v -e .

STEP 5 - Before running
-----------------------

When you want to execute some simulations on some Linux architectures,
you can encounter this kind of error:

.. code:: bash

   <...>/libG4particles.so: cannot allocate memory in static TLS block

In such a case, you can compile Geant4 using `tls option <#step-1-geant4-and-qt>`_ or in the same
terminal and before to run a python script, export this line:

.. code:: bash

   export LD_PRELOAD=<path to libG4processes>:<path to libG4geometry>:${LD_PRELOAD}

Note that this is not the case on all Linux architectures, only some (we
don’t know why).

Then, you can run the tests with:

.. code:: bash

   opengate_tests

**Optional**

Some tests (e.g. test034) needs
`gaga-phsp <https://github.com/dsarrut/gaga-phsp>`__ which needs
`pytorch <https://pytorch.org/>`__ that cannot really be automatically
installed by the previous pip install (at least we don’t know how to
do). So, in order to run those tests, you will have to install both
pytorch and gaga-phsp first with:

.. code:: bash

   python -m pip install torch
   python -m pip install gaga-phsp
   python -m pip install garf



Documentation for the documentation
-----------------------------------

The document is created with `readthedoc <https://docs.readthedocs.io/en/stable/index.html>`_. To build the html pages locally, use `make html` in the `docs/` folder of the source directory. Configuration is in the `docs/source/conf.py` file. The current theme is `sphinx_pdj_theme <https://github.com/jucacrispim/sphinx_pdj_theme>`_.

You also need to install some packages : ``python -m pip install sphinx sphinx-copybutton pydata-sphinx-theme``

Figures are PNG files in ``docs/source/figures``. When a figure is drawn by a script (a diagram, not a simulation result), the script is in ``docs/figures_scripts``, named ``make_figure_<name>.py``; by default it writes ``docs/source/figures/<name>.png``. Run it again after changing the figure. To open the full-size image when the reader clicks on it, add ``:target: ../_images/<name>.png`` to the ``image`` directive.

Help with reStructuredText syntax:

- `quickref <https://docutils.sourceforge.io/docs/user/rst/quickref.html>`_
- `directives <https://docutils.sourceforge.io/docs/ref/rst/directives.html>`_
- `sphinx for python <https://www.sphinx-doc.org/en/master/usage/domains/python.html>`_
