# The public relay list

The list lives at https://hamzainaan.github.io/cable/. It shows relays that people
run for everyone to use.

## Ask to be listed

1. Set up your relay with `install.sh`. See [server.md](server.md).
2. Open the [request form](https://github.com/hamzainaan/cable/issues/new?template=relay.yml)
   and fill it in.

## How a request is reviewed

1. A maintainer connects two clients through the relay and sends a message.
2. They check that TLS 1.3 works and the certificate is valid.
3. If all is well, they add the relay to `site/servers.json` in a pull request
   that links the request, then close the request.
4. When the pull request is merged, the page updates by itself.

## The list file

`site/servers.json` is a list of relays:

```json
[
  {
    "host": "relay.example.com",
    "port": 14770,
    "location": "Frankfurt, Germany",
    "operator": "github-user-name",
    "since": "2027-01-05",
    "note": "Optional, one or two short sentences."
  }
]
```

| Field      | Meaning                                  |
| ---------- | ---------------------------------------- |
| `host`     | the relay's domain, in lowercase         |
| `port`     | the relay's port                         |
| `location` | city and country of the server           |
| `operator` | the GitHub user who asked for the listing |
| `since`    | the day it was listed, as `YYYY-MM-DD`   |
| `note`     | optional, up to 200 characters           |

Check the file before you open a pull request:

```bash
python3 scripts/check_relays.py
```

## Removing a relay

A relay leaves the list in a pull request when its operator asks, when it is
down for a long time, or when it breaks a promise from the request form.
