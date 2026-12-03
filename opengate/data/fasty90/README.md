# GATE 9.4.1 FastY90 water kernel

`gate9_4_1_water.npz` contains the OpenGATE Collaboration’s numerical tables
from [GATE 9.4.1](https://github.com/OpenGATE/Gate/blob/v9.4.1/source/physics/src/GateSourceFastY90Tables.cc).
They retain their original values and license. See [LICENSE.md](../../../LICENSE.md).
The [GATE 9 user guide](https://opengate.readthedocs.io/en/v9.2/source_and_particle_management.html#the-fasty90-source)
describes the bremsstrahlung kernel as calculated for a point source in water.

| Array | Shape | Contents |
| --- | --- | --- |
| `mEnergyTable` | `(200,)` | Bremsstrahlung probability per decay in 10 keV bins from 0 to 2 MeV |
| `mRangeTable` | `(100, 120)` | Displacement weights in 0.1 mm bins from 0 to 12 mm, by 20 keV photon energy bin |
| `mAngleTable` | `(100, 180)` | Angle weights between displacement and photon direction in 1° bins from 0 to 180°, by 20 keV photon energy bin |
| `mPositronEnergyTable` | `(738,)` | Positron energy cumulative distribution at integer keV from 0 to 737 keV |

To reproduce the archive, download `GateSourceFastY90Tables.cc` from the
linked tag, then run this command from the repository root with NumPy installed.

```sh
python - /path/to/GateSourceFastY90Tables.cc <<'PY'
from pathlib import Path
import re
import sys

import numpy as np

source = Path(sys.argv[1]).read_text()
shapes = {
    "mEnergyTable": (200,),
    "mRangeTable": (100, 120),
    "mAngleTable": (100, 180),
    "mPositronEnergyTable": (738,),
}
tables = {}
for name, shape in shapes.items():
    block = re.search(rf"::{name}(?:\[\d+\])+\s*=\s*\{{(.*?)\}};", source, re.S)[1]
    values = block.replace("{", "").replace("}", "").strip().rstrip(",")
    tables[name] = np.fromstring(values, sep=",", dtype="<f8").reshape(shape)
np.savez_compressed("opengate/data/fasty90/gate9_4_1_water.npz", **tables)
PY
```
