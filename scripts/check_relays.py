import json
import re
import sys
from datetime import date
from pathlib import Path

LIST = Path(__file__).parents[1] / "site" / "servers.json"
REQUIRED = {"host", "port", "location", "operator", "since"}
OPTIONAL = {"note"}
HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
OPERATOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")


def problems(relay: object) -> list[str]:
    if not isinstance(relay, dict):
        return ["is not an object"]
    found = [f"misses {key}" for key in sorted(REQUIRED - relay.keys())]
    found += [f"has unknown {key}" for key in sorted(relay.keys() - REQUIRED - OPTIONAL)]
    if found:
        return found
    if not HOST.match(str(relay["host"])):
        found.append("has a bad host")
    if type(relay["port"]) is not int or not 0 < relay["port"] < 65536:
        found.append("has a bad port")
    if not OPERATOR.match(str(relay["operator"])):
        found.append("has a bad operator")
    try:
        date.fromisoformat(str(relay["since"]))
    except ValueError:
        found.append("has a bad since date")
    for key in ("location", "note"):
        if not isinstance(relay.get(key, ""), str) or len(relay.get(key, "")) > 200:
            found.append(f"has a bad {key}")
    return found


def main() -> None:
    relays = json.loads(LIST.read_text())
    if not isinstance(relays, list):
        sys.exit("servers.json must be a list")
    errors = [
        f"relay {index + 1} {problem}"
        for index, relay in enumerate(relays)
        for problem in problems(relay)
    ]
    hosts = [relay.get("host") for relay in relays if isinstance(relay, dict)]
    errors += [f"{host} is listed twice" for host in sorted(set(hosts)) if hosts.count(host) > 1]
    if errors:
        sys.exit("\n".join(errors))
    print(f"servers.json is fine, {len(relays)} relays")


if __name__ == "__main__":
    main()
