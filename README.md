# tizen-netflix-to-plex

> Makes the NETFLIX button on a Samsung Tizen TV remote open Plex instead.

Samsung doesn't let you remap the NETFLIX button. This small service polls the
TV's local API; when Netflix becomes the visible app it launches Plex, waits
until Plex is on screen, then closes Netflix in the background.

Heads-up: while it runs, Netflix can't be used on the TV at all. Every launch
gets switched to Plex.

Tested on a 2019 Samsung UE55RU8000 (Tizen).

## Usage

```shell
docker run -d --restart unless-stopped \
  -e TV_IP=192.168.50.61 \
  -e TV_TOKEN=<token> \
  ghcr.io/hobroker/tizen-netflix-to-plex:latest
```

The container only needs outbound access to the TV on ports 8001/8002. No
inbound ports and no volumes are needed.

### Getting a token

Run the container once without `TV_TOKEN`. The TV shows an **Allow** prompt;
accept it with the remote, and the token is printed to the log:

```
WARNING Paired. Set this as TV_TOKEN to skip pairing next time: 12345678
```

If no prompt appears, enable it at TV Settings > General > External Device
Manager > Device Connect Manager > Access Notification.

## Configuration

| Variable       | Default                     | Description                                   |
| -------------- | --------------------------- | --------------------------------------------- |
| `TV_IP`        | (required)                  | TV address                                    |
| `TV_TOKEN`     | (none, pairs on start)      | Pairing token                                 |
| `TV_PORT`      | `8002`                      | Secure websocket port                         |
| `TV_NAME`      | `NetflixToPlex`             | Name shown in the TV's device list            |
| `NETFLIX_IDS`  | `3201907018807,11101200001` | Netflix app IDs to watch (comma-separated)    |
| `PLEX_ID`      | `3201512006963`             | Plex app ID                                   |
| `POLL_SECONDS` | `0.7`                       | Poll interval                                 |
| `LOG_LEVEL`    | `INFO`                      | `DEBUG`, `INFO`, `WARNING`                    |

App IDs vary by model and firmware. To list the ones installed on your TV:

```shell
docker run --rm -e TV_IP=192.168.50.61 -e TV_TOKEN=<token> \
  --entrypoint python ghcr.io/hobroker/tizen-netflix-to-plex:latest -c \
  "import os; from samsungtvws import SamsungTVWS; \
   [print(a['appId'], a['name']) for a in SamsungTVWS(os.environ['TV_IP'], port=8002, token=os.environ['TV_TOKEN']).app_list()]"
```

## Releases

Pushing to `master` runs [semantic-release](https://semantic-release.gitbook.io/):
[conventional commit](https://www.conventionalcommits.org/) messages decide the next
version (`fix:` → patch, `feat:` → minor, `feat!:` / `BREAKING CHANGE` → major).
It tags the release, updates `CHANGELOG.md`, and pushes a multi-arch
(`linux/amd64`, `linux/arm64`) image to `ghcr.io/hobroker/tizen-netflix-to-plex`
tagged `latest`, `X.Y.Z`, `X.Y` and `X`.
