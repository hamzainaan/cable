# Running a relay

## What you need

- A Linux server with systemd: Debian, Ubuntu, Fedora or a close relative.
- A domain name with an A or AAAA record that points to the server.
- Root access.
- Port 80 free for a moment, if you want a free Let's Encrypt certificate.

If your cloud provider has its own firewall, open your relay port there too
(14770 by default), and port 80 when the certificate is requested or renewed.

## Install

```bash
git clone https://github.com/hamzainaan/cable.git
cd cable
sudo ./install.sh
```

The script asks for:

1. the domain name,
2. the port (default 14770),
3. how many clients can be online, in total and per IP address,
4. where the certificate comes from: Let's Encrypt or your own files.

It shows a short plan and waits for your yes. Then it:

1. installs the build tools, OpenSSL and certbot,
2. builds the relay from source and runs its tests,
3. creates a `cable` system user with no login and no home,
4. gets the certificate and sets up automatic renewal,
5. writes a locked-down systemd service,
6. opens the port in ufw or firewalld if one is active,
7. starts the relay and checks the TLS connection.

## Update

Pull the new code and run the script again. It remembers your answers.

```bash
git pull
sudo ./install.sh
```

## Daily use

| Task                | Command                              |
| ------------------- | ------------------------------------ |
| see the status      | `systemctl status cable-relay`       |
| read the logs       | `journalctl -u cable-relay`          |
| reload certificates | `systemctl reload cable-relay`       |
| restart             | `systemctl restart cable-relay`      |
| remove everything   | `sudo ./install.sh uninstall`        |

The relay logs only start, stop, reload and errors. It never logs names,
addresses or traffic.

## Files

| Path                             | What it is                         |
| -------------------------------- | ---------------------------------- |
| `/usr/local/bin/cable-relay`     | the relay program                  |
| `/etc/cable/relay.env`           | your settings                      |
| `/etc/cable/tls/`                | the certificate the relay reads    |
| `/etc/cable/deploy-hook.sh`      | copies renewed certificates        |
| `/etc/systemd/system/cable-relay.service` | the service               |

## Certificates

With Let's Encrypt, certbot renews the certificate by itself. After each renewal
it copies the new files into `/etc/cable/tls/` and reloads the relay.
Open connections stay up during a reload.

With your own files, copy new files in place and run the script again before
they expire.

## Security of the service

The relay runs as the `cable` user with almost no rights:

- no root, no extra capabilities (except to bind a port below 1024, if you choose one),
- read-only view of the system, no access to home folders,
- only the system calls a network service needs,
- only IPv4 and IPv6 sockets.

## Running by hand

You can also build and run the relay yourself:

```bash
cd server
make
make test
./cable-relay -c cert.pem -k key.pem -p 14770
```

| Flag | Meaning                          | Default |
| ---- | -------------------------------- | ------- |
| `-c` | certificate chain file (PEM)     | needed  |
| `-k` | private key file (PEM)           | needed  |
| `-p` | port                             | 14770   |
| `-m` | most clients at the same time    | 1024    |
| `-i` | most connections from one IP     | 8       |

Send `SIGHUP` to reload the certificate. Send `SIGTERM` to stop.
