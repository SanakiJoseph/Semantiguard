#!/usr/bin/env python3
"""SemantiGuard v2 Mininet/BMv2 topology runner.

Phase 1 responsibility
----------------------
This file standardises the experiment topology and configuration.  It does not
implement or modify the SemantiGuard P4 admission algorithm; that work belongs
to Phase 2.

The topology deliberately separates the SALR source (h1) from the legitimate
source (h3), with h2 acting as the common target/server.  Each source therefore
has a different configured `srcAddr & 1023` register index in the current
prototype.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from typing import Any, Dict, Iterable, Optional

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment-specific
    raise SystemExit(
        "PyYAML is required. Install it with: python3 -m pip install pyyaml"
    ) from exc


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "experiment_config.yaml"


def _absolute(project_root: Path, configured_path: str) -> Path:
    path = Path(configured_path).expanduser()
    return path if path.is_absolute() else project_root / path


def load_config(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise ValueError("The experiment configuration must be a YAML mapping.")
    return data


def derive_register_index(ip_text: str, register_size: int) -> int:
    """Reproduce the current P4 index expression for power-of-two REG_SIZE."""
    if register_size <= 0 or register_size & (register_size - 1):
        raise ValueError("register_size must be a positive power of two.")
    return int(ipaddress.IPv4Address(ip_text)) & (register_size - 1)


def validate_config(config: Dict[str, Any], strict_files: bool = False) -> None:
    required_top = {"project", "paths", "switch", "network", "hosts", "semantiguard"}
    missing = sorted(required_top - set(config))
    if missing:
        raise ValueError(f"Missing top-level configuration sections: {', '.join(missing)}")

    hosts = config["hosts"]
    if set(hosts) != {"h1", "h2", "h3"}:
        raise ValueError("Phase 1 requires exactly h1, h2, and h3.")

    register_size = int(config["switch"]["register_size"])
    seen_ips: set[str] = set()
    seen_macs: set[str] = set()
    seen_ports: set[int] = set()
    seen_indices: set[int] = set()

    for name, host in hosts.items():
        ip = str(ipaddress.IPv4Address(host["ip"]))
        prefix_length = int(host["prefix_length"])
        ipaddress.IPv4Network(f"{ip}/{prefix_length}", strict=False)
        mac = str(host["mac"]).lower()
        port = int(host["switch_port"])
        configured_index = int(host["register_index"])
        derived_index = derive_register_index(ip, register_size)

        if configured_index != derived_index:
            raise ValueError(
                f"{name}: configured register index {configured_index} does not match "
                f"srcAddr & {register_size - 1} = {derived_index}."
            )
        if ip in seen_ips:
            raise ValueError(f"Duplicate host IP: {ip}")
        if mac in seen_macs:
            raise ValueError(f"Duplicate host MAC: {mac}")
        if port in seen_ports:
            raise ValueError(f"Duplicate switch port: {port}")
        if configured_index in seen_indices:
            raise ValueError(
                f"Register-index collision in the Phase 1 address plan: {configured_index}"
            )

        seen_ips.add(ip)
        seen_macs.add(mac)
        seen_ports.add(port)
        seen_indices.add(configured_index)

    sem = config["semantiguard"]
    b_max = int(sem["budget_cap"])
    base = int(sem["salr_base_cost"])
    max_admit = int(sem["maximum_potentially_admissible_r"])
    min_reject = int(sem["minimum_always_rejected_r"])
    if base * (max_admit + 1) != b_max:
        raise ValueError("Configured R=99 boundary is inconsistent with B_MAX and base cost.")
    if base * (min_reject + 1) <= b_max:
        raise ValueError("Configured R=100 boundary is not strictly above B_MAX.")

    if strict_files:
        rules = _absolute(PROJECT_ROOT, config["paths"]["forwarding_rules"])
        if not rules.is_file():
            raise FileNotFoundError(f"Forwarding rules file not found: {rules}")


def print_summary(config: Dict[str, Any]) -> None:
    print("SemantiGuard v2 Phase 1 configuration is valid.")
    print(f"Paradigm: {config['project']['paradigm']}")
    print(
        f"Switch: {config['switch']['name']} | Thrift: "
        f"{config['switch']['thrift_port']} | REG_SIZE: "
        f"{config['switch']['register_size']}"
    )
    print("Hosts:")
    for name, host in config["hosts"].items():
        print(
            f"  {name}: {host['role']}, {host['ip']}/{host['prefix_length']}, "
            f"MAC {host['mac']}, s1 port {host['switch_port']}, "
            f"index {host['register_index']}"
        )
    print(
        "Boundary: R=99 may be admitted from a full bucket; "
        "R=100 is always rejected under the declared-cost model."
    )


def resolve_executable(configured: str) -> str:
    candidate = Path(configured).expanduser()
    if candidate.is_absolute():
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            raise FileNotFoundError(f"Executable is not available: {candidate}")
        return str(candidate)
    resolved = shutil.which(configured)
    if resolved is None:
        raise FileNotFoundError(f"Executable not found on PATH: {configured}")
    return resolved


def load_forwarding_rules(cli_executable: str, thrift_port: int, rules_path: Path) -> None:
    if not rules_path.is_file():
        raise FileNotFoundError(f"Forwarding rules file not found: {rules_path}")
    with rules_path.open("rb") as rules:
        result = subprocess.run(
            [cli_executable, "--thrift-port", str(thrift_port)],
            stdin=rules,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
    output = result.stdout.decode("utf-8", errors="replace")
    if result.returncode != 0 or "Invalid" in output or "Error" in output:
        raise RuntimeError(
            "Failed to load forwarding rules. CLI output follows:\n" + output
        )
    print(f"Loaded forwarding rules from {rules_path}")


def configure_host(host: Any, host_name: str, config: Dict[str, Any]) -> None:
    host_cfg = config["hosts"][host_name]
    network_cfg = config["network"]
    interface = str(host_cfg["interface"])

    host.cmd(f"ip link set dev {interface} up")
    if bool(network_cfg.get("disable_ipv6", True)):
        host.cmd("sysctl -qw net.ipv6.conf.all.disable_ipv6=1")
        host.cmd("sysctl -qw net.ipv6.conf.default.disable_ipv6=1")
        host.cmd("sysctl -qw net.ipv6.conf.lo.disable_ipv6=1")

    host.cmd("sysctl -qw net.ipv4.conf.all.rp_filter=0")
    host.cmd("sysctl -qw net.ipv4.conf.default.rp_filter=0")

    for offload in network_cfg.get("disable_offloads", []):
        host.cmd(f"ethtool -K {interface} {offload} off >/dev/null 2>&1 || true")

    supernet = str(network_cfg["experiment_supernet"])
    host.cmd(f"ip route replace {supernet} dev {interface}")

    if bool(network_cfg.get("static_neighbours", True)):
        for peer_name, peer_cfg in config["hosts"].items():
            if peer_name == host_name:
                continue
            host.cmd(
                f"ip neigh replace {peer_cfg['ip']} lladdr {peer_cfg['mac']} "
                f"nud permanent dev {interface}"
            )


class RuntimeContext:
    """Own the BMv2 process so shutdown remains deterministic."""

    def __init__(self) -> None:
        self.process: Optional[subprocess.Popen[bytes]] = None
        self.log_handle: Optional[Any] = None

    def start_switch(
        self,
        executable: str,
        json_path: Path,
        interfaces: Iterable[tuple[int, str]],
        thrift_port: int,
        device_id: int,
        log_path: Path,
        pcap_directory: Optional[Path],
        log_console: bool,
    ) -> None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_handle = log_path.open("wb")
        command = [executable]
        for port, interface in interfaces:
            command.extend(["-i", f"{port}@{interface}"])
        command.extend(["--thrift-port", str(thrift_port), "--device-id", str(device_id)])
        if pcap_directory is not None:
            pcap_directory.mkdir(parents=True, exist_ok=True)
            command.extend(["--pcap", str(pcap_directory)])
        if log_console:
            command.append("--log-console")
        command.append(str(json_path))

        print("Starting BMv2:", " ".join(command))
        self.process = subprocess.Popen(command, stdout=self.log_handle, stderr=subprocess.STDOUT)
        time.sleep(1.0)
        if self.process.poll() is not None:
            raise RuntimeError(f"BMv2 exited during startup. Inspect {log_path}")

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        if self.log_handle is not None:
            self.log_handle.close()


def run_network(args: argparse.Namespace, config: Dict[str, Any]) -> None:
    # Delay Mininet imports so --validate-only works on non-Mininet machines.
    try:
        from mininet.cli import CLI
        from mininet.link import Link
        from mininet.net import Mininet
        from mininet.node import Host, Switch
        from mininet.topo import Topo
        from mininet.log import setLogLevel
    except ImportError as exc:  # pragma: no cover - environment-specific
        raise SystemExit("Mininet is required to start the topology.") from exc

    setLogLevel(args.log_level)

    json_path = Path(args.json).expanduser().resolve()
    if not json_path.is_file():
        raise FileNotFoundError(
            f"BMv2 JSON not found: {json_path}. Compile the selected P4 program first."
        )

    switch_executable = resolve_executable(args.switch_executable or config["switch"]["executable"])
    cli_executable = resolve_executable(args.cli_executable or config["switch"]["cli_executable"])

    class InterfaceOnlySwitch(Switch):
        """Create fixed Mininet switch interfaces without launching another switch."""

        def start(self, controllers: Any) -> None:
            return None

        def stop(self, deleteIntfs: bool = True) -> None:
            if deleteIntfs:
                self.deleteIntfs()

    class StandardisedTopo(Topo):
        def build(self) -> None:  # type: ignore[override]
            s1 = self.addSwitch(config["switch"]["name"], cls=InterfaceOnlySwitch)
            for host_name, host_cfg in config["hosts"].items():
                host = self.addHost(
                    host_name,
                    cls=Host,
                    ip=f"{host_cfg['ip']}/{host_cfg['prefix_length']}",
                    mac=host_cfg["mac"],
                )
                port = int(host_cfg["switch_port"])
                self.addLink(
                    host,
                    s1,
                    cls=Link,
                    port2=port,
                    intfName1=host_cfg["interface"],
                    intfName2=f"{config['switch']['name']}-eth{port}",
                )

    if bool(config.get("runtime", {}).get("mininet_cleanup_before_start", True)):
        subprocess.run(["mn", "-c"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # InterfaceOnlySwitch lets Mininet create deterministic s1-ethN interfaces;
    # BMv2 simple_switch is then started explicitly on those interfaces.
    net = Mininet(topo=StandardisedTopo(), controller=None, autoSetMacs=False, build=True)
    runtime = RuntimeContext()
    try:
        net.start()

        for host_name in config["hosts"]:
            configure_host(net.get(host_name), host_name, config)

        interfaces = [
            (int(host_cfg["switch_port"]), f"{config['switch']['name']}-eth{host_cfg['switch_port']}")
            for host_cfg in config["hosts"].values()
        ]
        log_path = _absolute(PROJECT_ROOT, config["paths"]["switch_log"])
        pcap_directory = None
        if args.pcap:
            pcap_directory = _absolute(PROJECT_ROOT, config["switch"]["pcap_directory"])
        runtime.start_switch(
            executable=switch_executable,
            json_path=json_path,
            interfaces=interfaces,
            thrift_port=int(config["switch"]["thrift_port"]),
            device_id=int(config["switch"]["device_id"]),
            log_path=log_path,
            pcap_directory=pcap_directory,
            log_console=bool(config["switch"].get("log_console", True)),
        )

        if not args.skip_rules:
            rules_path = _absolute(PROJECT_ROOT, config["paths"]["forwarding_rules"])
            load_forwarding_rules(
                cli_executable,
                int(config["switch"]["thrift_port"]),
                rules_path,
            )

        print("\nSemantiGuard Phase 1 topology is active.")
        print("  h1: SALR source       10.0.1.1  index 257")
        print("  h2: target/server     10.0.2.2  index 514")
        print("  h3: legitimate source 10.0.3.3  index 771")
        print("Suggested connectivity checks:")
        print("  h1 ping -c 3 10.0.2.2")
        print("  h3 ping -c 3 10.0.2.2")

        if args.no_cli:
            while True:
                time.sleep(1)
        else:
            CLI(net)
    finally:
        runtime.stop()
        net.stop()
        if bool(config.get("runtime", {}).get("mininet_cleanup_before_start", True)):
            subprocess.run(["mn", "-c"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Experiment YAML file")
    parser.add_argument("--json", help="Compiled BMv2 JSON for the selected P4 variant")
    parser.add_argument("--validate-only", action="store_true", help="Validate and print the configuration")
    parser.add_argument("--strict-files", action="store_true", help="Also verify Phase 1 referenced files")
    parser.add_argument("--skip-rules", action="store_true", help="Do not load forwarding rules")
    parser.add_argument("--no-cli", action="store_true", help="Run without the Mininet interactive CLI")
    parser.add_argument("--pcap", action="store_true", help="Enable BMv2 PCAP output")
    parser.add_argument("--switch-executable", help="Override simple_switch executable")
    parser.add_argument("--cli-executable", help="Override simple_switch_CLI executable")
    parser.add_argument("--log-level", default="info", choices=["debug", "info", "output", "warning", "error"])
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config_path = Path(args.config).expanduser().resolve()
    config = load_config(config_path)
    validate_config(config, strict_files=args.strict_files)

    if args.validate_only:
        print_summary(config)
        return 0
    if not args.json:
        raise SystemExit("--json is required unless --validate-only is used.")
    run_network(args, config)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
