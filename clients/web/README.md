# cable in your browser

A chat page for cable that runs on your own computer.

Browsers cannot open raw TLS sockets, so this client has two small parts:

- **a local bridge** (`server.py`, `bridge.py`) that uses the Python client to talk
  to the relay and does all the encryption,
- **a page** (`static/`) that shows the chat in your browser.

The bridge listens only on `127.0.0.1`. Your keys never leave your computer.

```
browser  <-- http on 127.0.0.1 -->  bridge  <-- TLS 1.3 + tunnel -->  relay
```

## Run

```bash
pip install ./clients/python
python3 clients/web/server.py relay.example.com
```

Your browser opens the page. If it does not, open the link the bridge prints.

| Option          | Meaning                               | Default |
| --------------- | ------------------------------------- | ------- |
| `relay`         | relay domain to put in the form       | empty   |
| `--relay-port`  | relay port                            | 14770   |
| `--port`        | local port for the page               | 8470    |
| `--no-browser`  | only print the link                   | off     |

## Safety

- The link has a secret token after `#`. Only that link can use the bridge.
- The bridge refuses requests for other host names and from other web sites.
- The page loads nothing from the internet and shows messages as plain text.
- Closing or reloading the page keeps your tunnels; stopping the bridge ends them.
