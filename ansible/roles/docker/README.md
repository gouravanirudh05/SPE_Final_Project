# role: docker
Verifies (installs if absent) Docker Engine + compose plugin, ensures the service runs and
the user is in the `docker` group. An existing Docker CE install is left untouched.
Tags: `docker`. Needs become.
