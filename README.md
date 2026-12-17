# Multibody FEM – assemblies for the FreeCAD FEM workbench

Analyse an assembly of several parts the way you analyse a single part with
CalculiX: every part keeps **its own mesh and material**, the parts are joined
by **ties** (bonded faces), **contacts** (with or without friction) or
**bolts** (with preload), and one solver run computes the whole assembly.

Two solvers use the same analysis:

| Solver | What it does |
|---|---|
| **Multibody solver (CalculiX)** | Writes one CalculiX deck for all parts, runs `ccx`, loads the results into a result pipeline. Same task panel as FreeCAD's own CalculiX solver. |
| **code_aster solver (Salome-Meca)** | The pipeline FreeCAD → Salome-Meca → code_aster: exports geometry, groups, loads and connections; SALOME meshes the parts; code_aster solves; the results come back into FreeCAD. The study folder can also be opened and changed in Salome-Meca. |

Tested with FreeCAD 1.1.4 (Flatpak), CalculiX 2.23, code_aster 18.1 (conda-forge),
Salome-Meca 2025.1 (SALOME 9, code_aster 17.4; Apptainer container), Debian 13.

What changed in this version, in detail: [CHANGELOG.md](CHANGELOG.md).
A slide presentation of both routes: [docs/presentation/index.html](docs/presentation/index.html)
(PDF: [Multibody_FEM_in_FreeCAD.pdf](docs/presentation/Multibody_FEM_in_FreeCAD.pdf)).

---

## 1. Installation

1. **Addon Manager:** *Tools › Addon manager › ⚙ (Configure) › Custom
   repositories*, add `https://github.com/CalzitPLA/FreeCAD-FEM-Multibody`
   (branch `main`), then install *Multibody FEM* from the list.

   **Or by hand:** clone the repository (or link it) into FreeCAD's user `Mod`
   folder; `package.xml` at the top tells FreeCAD to load the subfolder
   `FemMultibody`:

   | FreeCAD | Mod folder |
   |---|---|
   | Flatpak 1.1 | `~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v1-1/Mod/` |
   | AppImage / distribution 1.1 | `~/.local/share/FreeCAD/v1-1/Mod/` |
   | Windows | `%APPDATA%\FreeCAD\v1-1\Mod\` |

   ```sh
   git clone https://github.com/CalzitPLA/FreeCAD-FEM-Multibody \
       ~/.var/app/org.freecad.FreeCAD/data/FreeCAD/v1-1/Mod/FreeCAD-FEM-Multibody
   ```
   (Linking only the subfolder `FemMultibody` into `Mod` works as well.)
2. Restart FreeCAD and switch to the **FEM** workbench. The Multibody commands
   are at the end of the **Solve** toolbar and the **Solve** menu.
3. CalculiX and Gmsh come with FreeCAD; nothing else is needed for the
   CalculiX solver.
4. For the code_aster solver (optional), see section 6.

To remove it, uninstall it in the Addon Manager or delete the folder (or link)
from the `Mod` folder.

---

## 2. Quick start

**Solve › Example: bolted lap joint** builds a ready-to-run model: two steel
plates (100 × 40 × 10 mm) overlapping by 40 mm, one M10 bolt with 10 kN
preload, frictional contact (μ = 0.2) between the plates, plate A clamped,
plate B pulled with 1 kN. Double-click **SolverMultibody** and press **Apply**
(about 5 minutes). Result: the bolt keeps its preload (9.9 kN), friction
carries the 1 kN, the bolt sees almost no shear.

---

## 3. Workflow

The analysis is set up with the normal FEM tools; only the meshes and the bolts are new.

1. **Parts.** Model each part as its own solid object (Part, PartDesign Body,
   imported STEP …), positioned in the assembly. Parts may touch; they must not
   be fused.
2. **Analysis.** *Model › Analysis container* (or let the Multibody commands create one).
3. **Meshes – Solve › Mesh parts.** Select the parts (or nothing = all visible
   solids), choose the element size and order. Every part gets its own Gmsh
   mesh object in the analysis. You can also make the meshes with *Mesh › Gmsh*
   or *Netgen*, one per part, and refine them with mesh regions as usual.
4. **Materials.** *Model › Solid material*. A material without references
   applies to all parts; otherwise reference the parts (select a part's solid).
5. **Supports and loads.** The FEM constraints, applied to faces of the parts:
   Fixed, Displacement, Force, Pressure, Self weight (gravity).
6. **Connections.**
   * **Solve › Connect touching parts** finds every pair of faces of different
     parts that touch (within a gap tolerance) and creates one **Tie**
     (bonded) or **Contact** (frictionless or with friction) per pair. The
     face of the part with the finer mesh becomes the slave (first reference).
   * Single connections: *Mechanical constraints › Tie* or *Contact* with two
     faces (first = slave, second = master).
   * **Solve › Bolt**: select a **hole wall** (or hole edge) – it defines the
     bolt axis – and the two **flat faces under the head and under the nut**,
     then click *Bolt*. Set the diameter (0 = from the hole), head diameter
     (0 = 1.8 d), preload, and the bolt material in the task panel.
     Without flat faces the bolt becomes a *pin*: the hole walls themselves
     are tied to the shank (no preload).
7. **Solver – Solve › Multibody solver (CalculiX)**, then double-click it.
   The task panel is FreeCAD's CalculiX panel: analysis type (static,
   frequency, buckling), *Write input file*, *Edit*, **Apply** = run.
8. **Results.** As with CalculiX: a result pipeline (displacement, stresses,
   von Mises, principal stresses), the `.dat` text, plus a **summary sheet**
   with reactions per support, bolt forces and frequencies. The summary also
   appears at the end of the solver log.

### Analysis types

| Type | Notes |
|---|---|
| static | Linear, unless there are contacts, bolt preloads or geometric nonlinearity; then nonlinear with automatic increments (solver properties *TimeInitialIncrement* … ). With preload, step 1 applies the preload, step 2 the loads (the preload is locked). |
| frequency | Contacts are treated as ties; preloads are ignored. |
| buckling | As frequency; loads as in static. |

### Bolt model (CalculiX)

The bolt is meshed as a solid: nut, shank and head (structured hexahedra and
wedges, `C3D8I`/`C3D6`). Head and nut are tied to the bearing faces within the
head diameter; the shank passes through the holes without touching them. The
preload uses CalculiX's `*PRE-TENSION SECTION` across the middle of the shank
(force in the preload step, locked afterwards). Two section cuts next to head
and nut give the bolt forces: axial force, shear force, bending moment,
nominal stress σ = N/A + M/W (A, W of the nominal diameter).

### Solver properties worth knowing

| Property | Default | Meaning |
|---|---|---|
| EquationSolverThreads | 1 | Threads of the equation solver. With CalculiX 2.23 and SPOOLES, several threads gave **silently wrong results** in our tests; keep 1 unless you use PaStiX/PARDISO. Other parts of CalculiX still use all cores. |
| TimeInitialIncrement | 0.1 s | First increment of nonlinear steps (step time 1). |
| OutputFrequency | 1 | 1 = results of the last increment of each step only; N > 1 = every N-th increment. |
| GeometricalNonlinearity | linear | `nonlinear` = NLGEOM. |

---

## 4. What happens when you press Apply

1. All meshes are read in CalculiX node order (FreeCAD's own Abaqus writer)
   and renumbered into one deck `multibody.inp`: one element set `P_<part>`
   per part, materials per part.
2. Constraints are resolved **per part**: a face reference only finds nodes of
   its own part's mesh, so touching parts never pick up each other's nodes.
   Forces are distributed with FEM's own routines (area/length weighted).
3. Ties become `*TIE`, contacts `*CONTACT PAIR` (surface to surface), bolts the
   solid bolt mesh with ties and pretension section.
4. CalculiX runs (`OMP_NUM_THREADS` from the FEM preferences,
   `CCX_NPROC_EQUATION_SOLVER` from the solver).
5. `.frd` → VTK → result pipeline (FreeCAD's converter), `.dat` → text object,
   `multibody.json` + `.dat` → summary (`multibody_summary.txt` and the sheet).

---

## 5. Scripting

```python
import FreeCAD as App, ObjectsFem
from femmultibody import solver, bolt, meshing, detect
from femmultibody.tools import MultibodyTools

doc = App.ActiveDocument
an = ObjectsFem.makeAnalysis(doc, "Analysis")
parts = [doc.PlateA, doc.PlateB]
meshing.mesh_parts(doc, an, parts, size=4.0)               # one Gmsh mesh per part
detect.connect(doc, an, detect.find_pairs(parts, 0.01), "contact", friction=0.2)
b = bolt.make(doc); b.References = [...]; b.Preload = "10 kN"; an.addObject(b)
s = solver.make(doc); an.addObject(s)
MultibodyTools(s).run(blocking=True)                        # write, solve, load results
```

---

## 6. code_aster via Salome-Meca

### 6.1 The pipeline

```
FreeCAD analysis ──export──▶ study/  study.json, parts/P*.brep, study.comm, study.export
                                │
             SALOME / Salome-Meca (salome_mesh.py): NETGEN mesh per part,
             groups found again by probe points, bolts as beams ──▶ mesh.med
                                │
             code_aster (run_aster study.export) ──▶ result.rmed, summary.json, result.vtu
                                │
FreeCAD ◀──── result pipeline (result.vtu) + summary sheet
```

* **study.json** – solver-neutral description: parts (BREP files, mesh size and
  order of the FreeCAD mesh objects, material), every face/edge/vertex a load,
  support or connection acts on (group `F1`, `F2`, … with a probe point and its
  area/length for checking), materials, loads, ties, contacts, bolts.
* **salome_mesh.py** – runs inside SALOME: imports the BREPs, rebuilds the
  groups (`GetFaceNearPoint` + area check), meshes each part with
  NETGEN 1D-2D-3D (same size and order as in FreeCAD), concatenates the parts
  into one mesh `assembly` with groups `P1…` (volumes), `F…/E…/V…` (cells and
  nodes), and bolt nodes/beams (`B1`, `B1_S1`, `B1_S2`), writes `mesh.med`.
* **study.comm** – plain code_aster commands (readable, editable, opens in
  AsterStudy):
  * `AFFE_MODELE` (3D, `POU_D_T` for bolts), materials, `DDL_IMPO`,
    `FORCE_FACE`, `FORCE_ARETE`, `FORCE_NODALE`, `PRES_REP`, `PESANTEUR`;
  * ties → `LIAISON_MAIL`;
  * bolts → beams with `LIAISON_SOLIDE` to the bearing areas (node groups
    made with `DEFI_GROUP ENV_SPHERE ∩ face`);
  * preload → thermal shrinkage of the bolt beam (temperature field on the
    bolt only, `AFFE_VARC`), calibrated in up to four trial solutions to the
    target force (`PRE_EPSI` on beams was tried: it changes the reported force
    but applies no load to the joint);
  * contacts → `DEFI_CONTACT`, continuous formulation, **fully penalised**:
    normal penalty = the contact's *Slope*, friction penalty = its
    *StickSlope* (the same parameters CalculiX uses); touching faces start
    closed. Penalised friction together with code_aster's default
    augmented-Lagrangian normal contact limited sliding friction to about a
    quarter of μN in tests, and Lagrangian friction gave singular matrices;
  * `MECA_STATIQUE`, or `STAT_NON_LINE` with contact or preload, or
    `CALC_MODES`;
  * reactions (`POST_RELEVE_T`), bolt forces (`SIEF_ELNO`), MED output, and a
    VTU file for FreeCAD (medcoupling).
* **runner.py** – runs the stages (standard library only).

### 6.2 Installing code_aster and SALOME

* **code_aster without root** (used for the tests here):
  ```sh
  mkdir -p ~/Software/code-aster && cd ~/Software/code-aster
  pixi init --channel conda-forge && pixi add "code-aster=*=*nompi*"
  # run_aster: ~/Software/code-aster/.pixi/envs/default/bin/run_aster
  ```
* **Salome-Meca without root** (used for the tests here): the official image is a
  Singularity file, run by Apptainer from conda-forge (needs unprivileged user
  namespaces and `/dev/fuse`, standard on current distributions):
  ```sh
  mkdir -p ~/Software/salome-meca && cd ~/Software/salome-meca
  pixi init && pixi add apptainer        # apptainer + squashfuse + fuse-overlayfs
  # open-simulation-center.org > code_aster > SALOME_MECA > 2025:
  #   salome_meca-lgpl-2025.1.0-1-20251026-scibian-12.sif (5.3 GB) into this folder
  #   (the download link expires after ~15 min; a stalled browser download can be resumed)
  PATH=$PWD/.pixi/envs/default/bin:$PATH apptainer run --app install salome_meca-*.sif
  ```
  Call the starter script this writes (`./salome_meca-lgpl-2025…`) through a small
  wrapper that
  - puts `.pixi/envs/default/bin` first on `PATH` (without `squashfuse` Apptainer
    unpacks the whole image into a temporary folder on every start) and sets
    `APPTAINER_TMPDIR` / `APPTAINER_CACHEDIR` to a folder on disk;
  - on a Wayland desktop sets `QT_QPA_PLATFORM=xcb` (otherwise the 3D views fail
    with *X Error BadWindow*);
  - for the NVIDIA GPU on a host newer than the image (Debian 12) passes
    `--use-embedded-gl-libs` and the SALOME option `-- --keep-paths`; without it
    the GUI crashes (host libGL needs a newer glibc) or silently falls back to
    software rendering. `--soft` always works (Mesa llvmpipe).

  A second wrapper `salome` = `<wrapper> --soft -- "$@"` behaves like a native
  SALOME launcher (`salome -t script.py args:DIR`); put it on `PATH` (e.g.
  `~/.local/bin`, which `flatpak-spawn --host` also sees) and the default
  *SALOME launcher* `salome` works as is.
* **SALOME** alone (salome-platform.org) works too for the meshing stage.
* Without SALOME, choose **Mesh: FreeCAD meshes**: the FreeCAD Gmsh meshes are
  written to `mesh.med` with medcoupling (from the code_aster installation),
  same groups, same `.comm`.

### 6.3 In FreeCAD

**Solve › code_aster solver (Salome-Meca)**, double-click it, set *Mesh*
(SALOME or FreeCAD meshes), the *SALOME launcher* and the *run_aster* command
(remembered for the next time), press **Apply**. *Write study* only exports;
*Open study folder* / *Edit .comm* for working on it in Salome-Meca. With the
FreeCAD Flatpak the pipeline runs on the host through `flatpak-spawn --host`.

### 6.4 From a terminal

```sh
cd <working dir>/study
python3 runner.py . --salome salome --run-aster /path/to/run_aster   # mesh + solve
python3 runner.py . --stage mesh  --salome /path/to/salome              # SALOME wrapper
python3 runner.py . --stage solve --run-aster "/path/to/salome shell -- /opt/salome-meca/2025/V2025.1.0_scibian_univ/tools/Code_aster_stable-1740/bin/run_aster"
# ^ code_aster 17.4 of the image (same tie-test result as 18.1); it must run inside
#   "salome shell", otherwise it does not find libmed
```
In the Salome-Meca GUI: *File › Load Script* `salome_mesh.py` (with the study
folder as working directory), then import `study.comm` into AsterStudy.

---

## 7. Verification

Headless tests in `tests/`: `run_tests.sh` (CalculiX, via `FreeCADCmd`) and
`run_aster_tests.py [--salome /path/to/salome] /path/to/run_aster` (code_aster
route; with `--salome` the parts are meshed by `salome_mesh.py` in SALOME instead
of using the FreeCAD meshes). Results of the last run:

| Test | Result | Reference |
|---|---|---|
| Cantilever 200 × 20 × 10 mm in two tied parts, 100 N (CalculiX) | tip 0.7576 mm | one part 0.7576 mm, Timoshenko beam 0.7634 mm |
| same, code_aster (FreeCAD meshes) | tip 0.7576 mm, σ_vM,max 59.6 MPa, reaction 100.0 N | CalculiX 0.7576 mm, beam 60 MPa |
| Block pressed on block by contact, 10 MPa on 40 × 40 mm | support reaction 16 000 N | 16 000 N |
| Lap joint, pin bolt only, 1 kN | bolt shear 996 N, reaction 1000 N | 1000 N |
| Lap joint, M10, 10 kN preload, friction μ = 0.2, then 1 kN | preload 9960 N; after loading 9914 N; bolt shear 8 N | 10 000 N; friction carries 1 kN < μF = 2 kN |
| Lap joint, beam bolt only, code_aster | shear 1000 N, bending 1.0·10⁴ N mm | load × eccentricity 10 mm |
| Block pressed with 16 kN, pulled sideways by a prescribed displacement, μ = 0.2, code_aster | sliding friction force 3200 N | μN = 3200 N |
| Lap joint, M10, 10 kN preload, friction, then 1 kN, code_aster | preload 10 000 N (calibration 7870 → 10 000 N); after loading 9947 N; bolt shear 7 N | CalculiX 9914 N and 8 N |
| First bending frequency, tied cantilever (CalculiX) | 209.52 Hz (= one part) | Euler-Bernoulli 208.9 Hz |
| same, code_aster | 209.52 / 415.89 / 1298.07 / 2494.47 Hz | CalculiX 209.52 / 415.89 / 1298.08 / 2494.49 Hz |
| All six code_aster cases with **SALOME meshing** (Salome-Meca 2025, NETGEN): tie / modal / bolt only / contact / friction / preloaded joint | tip 0.7573 mm, 100 N / 209.59 Hz / 1000 N / 16 000 N / 3200 N / preload 10 000 N, after loading 9949 N, bolt shear 37 N | as above (the shear differs with the mesh; friction still carries 96 %) |
| GUI: example → task panel → Apply (CalculiX) | 278 s, pipeline + text + sheet | – |
| GUI: code_aster solver task panel (FreeCAD meshes, Flatpak) | 5.7 s, pipeline + sheet | – |

---

## 8. Limitations and advice

* Parts must be solid meshes (tetrahedra, hexahedra, wedges). Shells and beams
  are not supported in multibody analyses.
* Contact problems are nonlinear: if CalculiX reports *too many cutbacks*,
  reduce *TimeInitialIncrement*, refine the contact faces (slave = finer
  mesh), or try a lower contact *Slope* (stiffness). Every part must be held
  by supports, ties or bolts – not by frictionless contact alone.
* Bolt preload is applied in static analyses only.
* Pin bolts (hole walls only) carry shear and tension but take no preload; the
  layer of shank next to a shear plane is left untied so that the bolt cut sees
  the full shear force.
* The SALOME meshing script is tested with Salome-Meca 2025 (SALOME 9, text
  mode, about 5 s per study for the test models).
* code_aster contact needs every part held while the contact pressure builds
  up (by supports, ties or bolts): at zero pressure Coulomb friction has no
  stiffness, so a part held only by friction is singular in the first increment.
* code_aster route: one material per part; bolts are `POU_D_T` beams (no solid
  bolt) tied rigidly to the bearing areas; their preload is a calibrated
  thermal shrinkage, so each preload costs one or two extra trial solutions.

---

## 9. Files

```
package.xml              add-on metadata (Addon Manager); loads FemMultibody/
CHANGELOG.md             what changed, in detail
FemMultibody/
  Init.py, InitGui.py    commands + workbench manipulator (FEM › Solve)
  Resources/icons/       command icons
  femmultibody/
    model.py             parts, materials, references (per part), numbering
    ccxwriter.py         CalculiX deck for the assembly
    solidbolt.py         solid bolt mesh (nut, shank, head)
    tools.py             run CalculiX, results, summary sheet
    results.py           .dat parsing: reactions, bolt forces, frequencies
    solver.py            solver object + task panel (CalculiX)
    bolt.py              bolt object + task panel
    detect.py            touching faces → Tie / Contact
    meshing.py           one Gmsh mesh per part
    examples.py          bolted lap joint
    commands.py          GUI commands
    aster/               FreeCAD → Salome-Meca → code_aster
      export.py  comm.py  salome_mesh.py  med_from_freecad.py  mbpost.py  runner.py  solver.py
tests/                   run_tests.sh (CalculiX), run_aster_tests.py (code_aster), GUI tests
examples/                bolted_joint.py (builds and solves the example), bolted_joint.FCStd
docs/presentation/       HTML slides + PDF: both solver routes, AI calculating + human review
```

License: LGPL-2.1-or-later (like FreeCAD).
