# Working in this repository

- A library here is generic: no name, setting, port or schema of any one application. If a file needs to know
  about an application, it does not belong here.
- Every name a library defines carries its prefix (`pconn_`, `pconn.`, `cfg_`). Rayfall has no modules, and
  `load` evaluates a file again each time it is called.
- Nothing runs on a server except from a package built from a commit (`deploy/arch`).
- Rayforce limitations get an upstream issue or pull request, not a workaround here.
