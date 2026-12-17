# Changelog

## 0.1.0 – 2026-12-17 (first published version)

This first version adds assemblies to FreeCAD's FEM workbench, with two solver
routes for the same analysis:

1. **CalculiX** in one run (the *Multibody solver*), used like FreeCAD's own
   CalculiX solver;
2. **FreeCAD → SALOME / Salome-Meca → code_aster** (the *code_aster solver*), with
   the study folder also usable in Salome-Meca.

The sections below explain what was added or changed, why, and how it was
checked.

---

### 1. Added: assemblies in the FEM workbench (both solvers)

**Model (`femmultibody/model.py`)**
- Every *FEM mesh* in the analysis is one **part**. Each part keeps its own
  mesh, element order and material. Parts with several solids are split by
  material with FreeCAD's `meshtools.get_femelement_sets`.
- The meshes are read with FreeCAD's own ABAQUS writer (`writeABAQUS`). Node
  and element numbers are then shifted per part, so all parts fit into one
  input deck.
- Each reference of a constraint (face, edge or vertex) is resolved against the
  part whose geometry it belongs to.
- Errors are reported as `ModelError` with a plain message (missing material,
  a face that belongs to no part, ...) instead of a solver crash.

**Connections**
- **Tie** and **Contact** reuse FreeCAD's existing constraint objects (*Tie*,
  *Contact* with Slope, Friction and StickSlope).
- **Bolt** is a new object, `Fem::ConstraintMultibodyBolt` (`bolt.py`). It has
  Diameter, HeadDiameter, Preload, Young's modulus, Poisson ratio and Density,
  and its own task panel where you pick faces or edges. The bolt axis comes from
  a hole wall (cylinder) or a circular edge. There are two styles:
  - *bearing*: the planar faces under head and nut, coupled within the
    HeadDiameter (default 1.8·d); takes a preload;
  - *pin*: hole walls only; takes no preload, and warns if one is set.
- **Detect connections** (`detect.py`) finds touching faces between parts by
  sampling, measures the touching area, and creates a Tie or a Contact. The
  finer mesh becomes the slave, and existing pairs are not duplicated.
- **Mesh parts** (`meshing.py`) creates one Gmsh mesh per part, with a
  suggested element size.

**GUI (`InitGui.py`, `commands.py`)**
- The commands sit in the FEM workbench, not in a separate workbench:
  - solver (CalculiX), solver (code_aster), mesh parts, detect connections,
    bolt, run, example;
  - they are appended to FEM's **Solve** toolbar and placed after
    *Solver CalculiX* in the **Solve** menu;
  - this is done by a workbench manipulator. A new toolbar is not possible,
    because FEM is a C++ workbench.
- **Run** opens the solver's task panel and applies it, the same as
  double-clicking the solver.
- **Example: bolted lap joint** builds a ready-to-run model: two plates, an M10
  bolt with 10 kN preload, contact with μ = 0.2, and a 1 kN pull.

### 2. Added: CalculiX route (`ccxwriter.py`, `solidbolt.py`, `solver.py`, `tools.py`, `results.py`)

- `SolverMultibodyCcx` is a subclass of FreeCAD's `SolverCalculiX`. It reuses
  FreeCAD's CalculiX task panel (`SolverCalculiX.ui`) and its process handling
  (`prepare` / `compute` / `update_properties`). Analysis types: static,
  frequency, buckling.
- **What the deck contains**
  - nodes and elements per part, each part in its own ELSET `P_<part>`;
  - materials and `*SOLID SECTION` per part;
  - supports, prescribed displacements, forces (distributed over faces and
    edges the same way FreeCAD FEM does it), pressures;
  - `*TIE`, and `*CONTACT PAIR` (surface to surface).
- **Bolts are meshed solids**: a structured O-grid with 12 sectors and an
  area-corrected radius. They are tied to the bearing faces and preloaded with
  `*PRE-TENSION SECTION`, and the bolt forces are measured with
  `*SECTION PRINT` cuts. The preload is applied in its own step, then fixed
  (`*BOUNDARY, FIXED`) for the load step.
- **Rejected alternatives** (kept out of the add-on on purpose):
  - CalculiX's U1 user beam: its internal forces do not match its stiffness,
    so Newton iterations never converge;
  - SPRING2: it has no rotational degrees of freedom;
  - pin bolts with a node ring shared at the shear plane: the layer next to the
    shear plane is now left untied, so the cut sees the full shear force.
- **Defaults for reliable results**
  - The equation-solver threads default to 1 (`CCX_NPROC_EQUATION_SOLVER=1`),
    because CalculiX 2.23 with 16 SPOOLES threads gave silently wrong results.
  - The initial time increment is 0.1.
  - `*NODE FILE` keeps only the last increment of each step.
- **Results**
  - The result pipeline is loaded at the last frame.
  - A summary spreadsheet holds support reactions (directions without a
    constraint are shown as *free*), bolt axial and shear forces before and
    after loading, and frequencies or buckling factors.
  - The same summary is written as `multibody_summary.txt`.
  - You get a warning when CalculiX needed cutbacks.

### 3. Added: FreeCAD → SALOME → code_aster route (`femmultibody/aster/`)

- `SolverMultibodyAster` has these settings:
  - analysis type;
  - *Mesh*: SALOME or the FreeCAD meshes;
  - the SALOME launcher, the `run_aster` command and, optionally, a Python with
    medcoupling.
  The task panel has *Write study*, *Open study folder* and *Edit .comm*.
- **Study folder** (`export.py`, `comm.py`)
  - `study.json`: parts, materials, groups (each with a probe point to find the
    face again), loads, ties, contacts and bolts;
  - `parts/*.brep`;
  - `study.comm` and `study.export`;
  - the scripts below, so the folder can be run anywhere.
- **Meshing**
  - `salome_mesh.py` runs inside SALOME in text mode. It builds one NETGEN mesh
    per part with the FreeCAD size and order, finds every face, edge and vertex
    group again from its probe point, adds the bolt nodes and SEG2 cells, and
    writes `mesh.med`.
  - Alternatively, `med_from_freecad.py` writes the FreeCAD meshes to MED with
    medcoupling. This is needed because FreeCAD's own MED export (MED 5.0)
    cannot be read by code_aster's libmed 4.2.
- **code_aster model (`comm.py`)**
  - Ties use `LIAISON_MAIL`. Contacts use `DEFI_CONTACT` (continuous
    formulation); see section 4.
  - Bolts are `POU_D_T` beams joined rigidly to the bearing areas.
  - **The preload is a calibrated thermal shrinkage.** `PRE_EPSI` on beams
    applies no load in code_aster, so the bolt gets α = 1e‑5 and a temperature
    field. The temperature change is calibrated in up to four trial solutions,
    until the bolt force equals the preload.
  - Modal analyses treat contacts as ties.
  - Several code_aster API details are handled:
    - `INST = 1.0` for `MECA_STATIQUE`;
    - `GROUP_NO` for nodal `POST_RELEVE_T`;
    - `DEFI_FICHIER(LIBERER)` before reading the result during the run;
    - `NOM_CHAM = 'TEMP'` for `EVOL_THER`.
- **Results**: `mbpost.py` converts the MED result to VTU (`result.vtu`) and
  writes `summary.json`. FreeCAD loads both into a result pipeline and a summary
  sheet.
- **Running it**
  - `runner.py` runs the mesh and solve stages and uses only the standard
    library.
  - From the FreeCAD Flatpak it runs on the host through
    `flatpak-spawn --host`, where SALOME and code_aster are installed.

### 4. Fixed: code_aster friction (bolt shear 702 N → 7 N)

**Symptom.** Preloaded lap joint: M10 bolt, 10 kN preload, μ = 0.2, 1 kN pull.
Friction can carry up to μ·F = 2 kN, so the bolt should see almost no shear.
CalculiX gave 8 N, but code_aster gave **702 N**.

**Investigation.**
- The contact status showed 10.1 kN of normal force, and most contact nodes
  sticking. Yet the interface carried only 288 N tangentially, the same for
  every friction setting.
- A small test isolated the friction: a block pressed with 16 kN and pulled
  sideways by a prescribed displacement. It slid at **851 N** instead of
  μN = 3200 N, about 27 %.
- None of these changed that number:
  - the penalty value, `ADAPTATION`, `SEUIL_INIT`;
  - linear or quadratic elements;
  - `CONTACT_INIT`, `TOLE_PROJ_EXT`;
  - a fixed-point friction loop.
- The other contact methods failed outright:
  - Lagrangian friction (`ALGO_FROT='STANDARD'`) gave singular friction
    multipliers;
  - the discrete formulation diverged;
  - Gauss-point integration gave singular matrices.

**Cause.** Code_aster's default normal contact (augmented Lagrangian,
`ALGO_CONT='STANDARD'`) combined with penalised friction
(`ALGO_FROT='PENALISATION'`) caps sliding friction at about 0.27·μN.

**Fix.** Contacts are now fully penalised:

```
ALGO_CONT='PENALISATION', ADAPTATION='NON', COEF_PENA_CONT=<Slope>,
ALGO_FROT='PENALISATION', COEF_PENA_FROT=<StickSlope>, RESI_FROT=1e-3
```

The stiffnesses come from the FreeCAD *Contact* object (Slope and StickSlope),
the same values CalculiX uses, so both solvers model the same interface.
`export.py` now passes StickSlope to the study.

**Result.**
- The friction block slides at exactly **3200 N** = μN.
- In the bolted joint, bolt shear is **7 N** (CalculiX 8 N). The bolt force
  after loading is 9947 N (CalculiX 9914 N).
- The run takes about 7 minutes instead of 20.

**Remaining limit.** At zero contact pressure, Coulomb friction has no
stiffness. So in code_aster every part must be held by supports, ties or bolts
while the contact pressure builds up.

### 5. Added: Salome-Meca 2025 support, tested

- **`salome_mesh.py` is now tested.** It ran with Salome-Meca 2025.1 (SALOME 9,
  NETGEN) on all test models. A study meshes in about 5 s.
- **Tests**
  - `tests/run_aster_tests.py` has a new option `--salome CMD`, which meshes
    every case in SALOME instead of using the FreeCAD meshes.
  - `tests/aster_export.py` takes the mesher from `MB_MESHER`.
- **README**
  - A recipe for running the official Salome-Meca Singularity image **without
    root**: Apptainer from conda-forge through pixi.
  - The three things that make it work on a current desktop:
    - put the environment's `bin` folder on `PATH`. Without `squashfuse`,
      Apptainer unpacks the 5.3 GB image to a temporary folder on every start;
    - set `QT_QPA_PLATFORM=xcb` on Wayland. Otherwise SALOME's 3D views fail
      with *X Error BadWindow*;
    - for NVIDIA GPU rendering on a host newer than the Debian 12 image, use
      `--use-embedded-gl-libs` together with SALOME's `--keep-paths`. Otherwise
      the GUI crashes (the host libGL needs glibc 2.38), or it silently falls
      back to software rendering.
  - A `salome` wrapper on `PATH` (e.g. `~/.local/bin`) makes the solver's
    default *SALOME launcher* work as it is, also from the FreeCAD Flatpak.
- The code_aster 17.4 inside the image also solves the generated studies,
  started through `salome shell -- …/run_aster`. It gives the same tie-test
  result as code_aster 18.1.

### 6. Changed: repository layout for publishing

- `package.xml`, `README.md` and `LICENSE` moved to the top of the repository.
  `package.xml` points to the subfolder `FemMultibody`, so the repository can
  be installed with the Addon Manager (custom repository) or cloned straight
  into `Mod`. Checked: FreeCAD loads the add-on from that layout, and all 7
  commands are registered.
- `package.xml` has the repository, bug-tracker and readme URLs.
- The GUI tests no longer contain absolute paths. They use the folder of the
  test file, `$MB_TESTS_DIR`, or the current directory.
- New: this changelog, and an HTML slide presentation in `docs/presentation/`.

### 7. Verification

**CalculiX tests**: `tests/run_tests.sh`, run with FreeCADCmd.

| Test | Result | Reference |
|---|---|---|
| Two tied parts, cantilever 200 × 20 × 10 mm, 100 N | tip 0.75761 mm | one part 0.7576 mm |
| Block pressed on block (contact), 10 MPa on 40 × 40 mm | reaction 16 000 N | 16 000 N |
| Detected connections | areas 200 / 800 mm², tip 0.75758 mm | geometry |
| First frequency of the tied cantilever | 209.52 Hz | one part 209.52 Hz |
| Pin bolt only, 1 kN | bolt shear 995.84 N | 1000 N |
| Preloaded joint (M10, 10 kN, μ = 0.2, 1 kN) | 9960 N → 9914 N, shear 8 N | friction carries the load |

**code_aster tests**: `tests/run_aster_tests.py`, all six cases on both mesh
routes.

| Case | FreeCAD meshes | SALOME meshes | Reference |
|---|---|---|---|
| tie | 0.7576 mm, 100 N | 0.7573 mm, 100 N | CalculiX 0.7576 mm |
| modal | 209.52 Hz | 209.59 Hz | CalculiX 209.52 Hz |
| bolt only | shear 1000 N | 1000 N | 1000 N |
| contact | 16 000 N | 16 000 N | 16 000 N |
| friction block | 3200 N | 3200 N | μN = 3200 N |
| preloaded joint | 10 000 → 9947 N, shear 7 N | 10 000 → 9949 N, shear 37 N | CalculiX 9914 N, 8 N |

On SALOME meshes the bolt shear differs because the mesh is different; friction
still carries 96 % of the load.

**GUI tests**: `tests/gui_test.py` (example → task panel → Apply) and
`tests/gui_test2.py` (Solve toolbar and menu, code_aster task panel).
