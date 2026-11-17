# role: docker
Ensures the Docker service runs and the user is in the `docker` group. Installs Ubuntu's
`docker.io` ONLY when no Docker distribution is present (never over Docker CE/Desktop).
Tags: `docker`. Needs become.
