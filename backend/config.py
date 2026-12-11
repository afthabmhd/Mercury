import os
import secrets
import tomllib
from dataclasses import dataclass
from pathlib import Path

BUS_API_PORT = 9998


def _secret_file(path: Path) -> str:
    """Read a random secret, creating it on first use."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "x") as f:
            f.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text().strip()


def cluster_secret() -> str:
    """Shared by the bus and the node that serves the dashboard."""
    return os.environ.get("MERCURY_CLUSTER_SECRET") or _secret_file(Path("data/cluster.secret"))


@dataclass
class NodeConfig:
    id: str
    label: str
    role: str
    data_dir: str
    dashboard: bool = False
    bus_host: str = "127.0.0.1"
    bus_port: int = 9999
    bus_api_port: int = BUS_API_PORT

    @property
    def jwt_secret(self) -> str:
        return _secret_file(Path(self.data_dir) / "jwt.secret")


def load_config() -> NodeConfig:
    with open(os.environ.get("CONFIG_PATH", "node_0.toml"), "rb") as f:
        raw = tomllib.load(f)
    node, bus = raw["node"], raw.get("virtual_bus", {})
    return NodeConfig(
        id=node["id"], label=node["label"], role=node["role"], data_dir=node["data_dir"],
        dashboard=node.get("dashboard", False),
        bus_host=bus.get("host", "127.0.0.1"), bus_port=bus.get("port", 9999))
