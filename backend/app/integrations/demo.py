"""Fixed snapshots. No network or caller-supplied fixture data."""

from app.integrations.base import Directory, Failure, Identity


class Demo:
    def __init__(self, stage: str = "current"):
        self.stage = stage

    def fetch(self, verify: bool) -> Directory:
        if self.stage == "outage":
            raise Failure("UNAVAILABLE")
        names = [
            "avery",
            "blair",
            "casey",
            "drew",
            "ellis",
            "frankie",
            "grace",
            "harper",
            "indigo",
            "jules",
            "kit",
            "leo",
            "maya",
            "noah",
            "olive",
            "quinn",
        ]
        if self.stage == "initial":
            names[0] = "avery-old"
            names[-1] = "former"
        members = tuple(
            Identity(
                str(1000 + i if name != "former" else 999), "sl-demo-" + name, "User"
            )
            for i, name in enumerate(names)
        )
        return Directory("harbour-labs-demo", () if verify else members)
