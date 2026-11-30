# samsung-remote-remap

> Remaps the NETFLIX and Prime Video buttons on a Samsung Tizen TV remote to another app, like Plex or Jellyfin.

Samsung doesn't let you remap the app buttons on its remotes. This small service
polls the TV's local API. When a remapped app (e.g. Netflix) becomes the visible
app, it launches the target app (e.g. Plex), waits until the target is on screen,
then closes the original app in the background.

You choose which buttons to remap and where each one goes. Apps you don't remap
keep working normally, so you can remap Prime Video and still use Netflix.

Tested on a 2019 Samsung UE55RU8000 (Tizen).

## Usage

```shell
docker run -d --restart unless-stopped \
  -e TV_IP=192.168.50.61 \
  -e TV_TOKEN=<token> \
  -e REMAP=netflix=plex,prime=plex \
  ghcr.io/hobroker/samsung-remote-remap:latest
```

The container only needs outbound access to the TV on ports 8001/8002. No
inbound ports and no volumes are needed.

### Choosing what to remap

`REMAP` is a comma-separated list of `source=target` rules. When the `source`
app opens, the service switches to `target`.

| `REMAP`                          | Effect                                         |
| -------------------------------- | ---------------------------------------------- |
| `netflix=plex` (default)         | NETFLIX button opens Plex                      |
| `prime=plex`                     | Prime Video button opens Plex, Netflix works   |
| `netflix=plex,prime=plex`        | Both buttons open Plex                         |
| `netflix=plex,prime=youtube`     | Each button goes to a different app            |
| `prime=<app ID>`                 | Prime Video opens any app by its ID            |

Each side is either a known app name or a raw Tizen app ID:

| Name      | App IDs                         |
| --------- | ------------------------------- |
| `netflix` | `3201907018807`, `11101200001`  |
| `prime`   | `3201512006785`                 |
| `disney`  | `3201901017640`                 |
| `youtube` | `111299001912`                  |
| `plex`    | `3201512006963`                 |

As a source, every listed ID is watched (IDs differ by model and firmware). As a
target, the first one is launched. Apps without a name here, like Jellyfin,
which is usually sideloaded on Tizen, work by their raw ID (see
[Finding app IDs](#finding-app-ids)).

Remapping a button makes that app unusable on the TV, since every launch gets
switched away.

### Getting a token

Run the container once without `TV_TOKEN`. The TV shows an **Allow** prompt;
accept it with the remote, and the token is printed to the log:

```
WARNING Paired. Set this as TV_TOKEN to skip pairing next time: 12345678
```

If no prompt appears, enable it at TV Settings > General > External Device
Manager > Device Connect Manager > Access Notification.

### Finding app IDs

To list the apps installed on your TV with their IDs:

```shell
docker run --rm -e TV_IP=192.168.50.61 -e TV_TOKEN=<token> \
  --entrypoint python ghcr.io/hobroker/samsung-remote-remap:latest -c \
  "import os; from samsungtvws import SamsungTVWS; \
   [print(a['appId'], a['name']) for a in SamsungTVWS(os.environ['TV_IP'], port=8002, token=os.environ['TV_TOKEN']).app_list()]"
```

## Configuration

| Variable       | Default         | Description                                           |
| -------------- | --------------- | ----------------------------------------------------- |
| `TV_IP`        | (required)      | TV address                                            |
| `TV_TOKEN`     | (none, pairs)   | Pairing token                                         |
| `REMAP`        | `netflix=plex`  | Remap rules, see [above](#choosing-what-to-remap)     |
| `TV_PORT`      | `8002`          | Secure websocket port                                 |
| `TV_NAME`      | `NetflixToPlex` | Name in the TV's device list (tokens are tied to it)  |
| `POLL_SECONDS` | `0.7`           | Poll interval                                         |
| `LOG_LEVEL`    | `INFO`          | `DEBUG`, `INFO`, `WARNING`                            |

`TV_NAME` keeps its old default so existing tokens keep working. Changing it
means pairing again.

## Releases

Pushing to `master` runs [semantic-release](https://semantic-release.gitbook.io/):
[conventional commit](https://www.conventionalcommits.org/) messages decide the next
version (`fix:` → patch, `feat:` → minor, `feat!:` / `BREAKING CHANGE` → major).
It tags the release, updates `CHANGELOG.md`, and pushes a multi-arch
(`linux/amd64`, `linux/arm64`) image to `ghcr.io/hobroker/samsung-remote-remap`
tagged `latest`, `X.Y.Z`, `X.Y` and `X`.
