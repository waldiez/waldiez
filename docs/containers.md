# In a container

One image has both commands: `waldiez`, and `wactorz` with waldiez in it. It is not published
yet: build it from a checkout, with podman or docker.

```sh
podman build -t waldiez .
docker build -f Containerfile -t waldiez .
```

The commands below say `docker`. With podman, use `podman`, and add `--userns=keep-id` beside
`--user`. Where SELinux is on (Fedora, RHEL), end each folder's `-v` with `:z`, as in
`-v "$PWD:/flows:z"`, or the container may not read it.

## Edit a folder of flows

```sh
docker run --rm -it --user "$(id -u):$(id -g)" \
  -p 127.0.0.1:8765:8765 -v "$PWD:/flows" --env-file .env waldiez
```

Open the address it prints. The folder is `/flows` inside; `--user` makes what Save writes
yours. `--env-file` gives it the [model's settings](running.md), and is not needed to edit.
Values in that file must not be quoted: docker keeps the quotes.

Publish the port on `127.0.0.1`, as above. The editor can run code, so it answers only to a page
opened on this machine, with the token in the address.

## Run a flow

```sh
docker run --rm -it --user "$(id -u):$(id -g)" \
  -v "$PWD:/flows" --env-file .env waldiez \
  waldiez run examples/reflection/reflection.waldiez -i "A post about bees."
```

`validate` and `export` go the same way. Every engine is in the image: a flow runs on its own, or on
the one `--engine` names. A module tool's own packages are not in the image:
build one from it that installs them.

```dockerfile
FROM waldiez
USER root
RUN pip install --no-cache-dir pandas
USER 1000
```

## wactorz, with the dashboard tab and the flow runner

```sh
docker run -d --name wactorz -p 127.0.0.1:8888:8888 \
  -v wactorz-state:/state --env-file .env -e API_KEY=choose-a-long-one waldiez wactorz
```

It needs an MQTT broker, named by `MQTT_HOST` in the settings (`127.0.0.1` there is the container
itself). wactorz asks for the `API_KEY` when the dashboard opens, and does not start without one.
Its state is in the volume, so runs waiting on a person are there after a restart.
