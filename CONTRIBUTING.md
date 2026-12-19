# Contributing

Thank you for helping. Please keep cable simple.

## Before you write code

- Small changes are easier to review than big ones.
- Open an issue first for new features, so we can agree on the idea.
- Less code is better than more code.

## Style

- C: run `make format` in `server/`. The rules are in `.clang-format`.
- Python: run `ruff format clients` and `ruff check clients`.
- Write no code comments. Clear names and small functions explain the code.
- Each file and function does one job.

## Tests

```bash
make -C server test
make -C server
pip install ./clients/python
python3 -m unittest discover -s clients/python/tests
PYTHONPATH=clients/web python3 -m unittest discover -s clients/web/tests
```

The Python tests also start a real relay from `server/cable-relay`.

## Commits

One short sentence in English, all lower case, no period at the end:

```
add ping frame to the relay
```

## Protocol changes

A change to the relay API or the tunnel must update
[docs/relay-api.md](docs/relay-api.md) or [docs/tunnel.md](docs/tunnel.md) in the same pull request.
