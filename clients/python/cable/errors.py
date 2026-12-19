class CableError(Exception):
    pass


class ProtocolError(CableError):
    pass


class RelayError(CableError):
    def __init__(self, code: int, name: str = ""):
        label = getattr(code, "name", code)
        super().__init__(f"relay error {label}" + (f" for {name}" if name else ""))
        self.code = code
        self.name = name


class TunnelError(CableError):
    pass
