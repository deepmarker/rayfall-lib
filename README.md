# rayfall-lib

Libraries for [Rayfall](https://github.com/RayforceDB/rayforce) services: small files a service `load`s.

| File | What it is |
|---|---|
| `lib/pconn.rfl` | One persistent outbound IPC connection: connect, retry with a growing delay, notice a dead peer, an idle watchdog, and callbacks to restore and to invalidate the service's own state. It does not decide whether missed data needs replay, a checkpoint or a snapshot: that is the application's. One loaded copy manages one connection and installs `.ipc.on.close`. |
| `lib/cfg.rfl` | Data-only configuration: one dictionary in a file named by an environment variable, read with `read-value` (no code is evaluated), and helpers to check keys and read a section or a value with a default. The schema is the application's. |

Each file's header says how to use it.

## Using them

Rayforce has no module system. `(load "pconn.rfl")` reads and evaluates the file, every time it is called (a
second load starts the library over), looking for a relative path in the working directory first and then below
`RAYFORCE_HOME`, a single directory. So:

- the package installs the files in `/usr/lib/rayfall/`, and a service sets `RAYFORCE_HOME=/usr/lib/rayfall` and
  starts in its own directory;
- load each library once, from the file that starts the service;
- a file of the service with the name of a library shadows it, silently: the libraries have distinctive names
  (`pconn`, `cfg`) and every name they define is prefixed (`pconn_`, `pconn.`, `cfg_`).

## Tests and package

    python3 test/run_tests.py                     # needs `rayforce` on PATH, or RAYFORCE=/path
    cd deploy/arch && makepkg -f                  # from a committed tree; runs the tests
