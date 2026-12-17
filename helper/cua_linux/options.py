from dataclasses import dataclass


@dataclass(frozen=True)
class Options:
    backend: str = "gnome"
    input_blocked: bool = True

    @classmethod
    def from_env(cls, env) -> "Options":
        return cls(input_blocked=env.get("DSH_CUA_LINUX_INPUT_BLOCKED") != "0")
