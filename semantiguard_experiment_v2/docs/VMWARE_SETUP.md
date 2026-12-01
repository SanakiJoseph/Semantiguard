# VMware environment record

## Purpose

Record the exact execution environment before compiling or running SemantiGuard.
Do not describe the processor ambiguously. Report the model printed by `lscpu`
inside the guest and separately record the physical host configuration where
available.

## Minimum record

| Item | Required evidence |
|---|---|
| VMware product and version | Screenshot or exported VM metadata |
| Host CPU | Host operating-system record |
| Guest-visible CPU | `lscpu` |
| Guest vCPUs | `lscpu` and VM settings |
| Host and guest RAM | VM settings and `free -h` |
| Storage | `lsblk` |
| Ubuntu release | `/etc/os-release` |
| Kernel | `uname -a` |
| Virtualization | `systemd-detect-virt` |
| P4 compiler | `p4c-bm2-ss --version` |
| BMv2 | `simple_switch --version` |
| Mininet | `mn --version` |
| Python | `python3 --version` |
| Scapy | Python package record |
| iperf3 | `iperf3 --version` |
| tcpdump | `tcpdump --version` |

## Automated collection

From the project root:

```bash
sudo scripts/collect_environment.sh \
  --output results/environment/phase8_host \
  --overwrite
```

Inspect:

```bash
cat results/environment/phase8_host/environment_summary.json
cat results/environment/phase8_host/lscpu.txt
cat results/environment/phase8_host/memory.txt
cat results/environment/phase8_host/os-release.txt
```

## VM preparation recommendations

- Use one fixed VM snapshot for all Phase 8 and Phase 9 runs.
- Disable automatic package upgrades during the final experiment window.
- Avoid unrelated CPU-intensive applications on the host.
- Keep the guest power plan fixed.
- Record whether nested virtualization, CPU pinning, or resource reservations are
  enabled.
- Do not change vCPU or RAM allocation between guarded and vanilla trials.
- Synchronize the guest clock before data collection, then record the time source.

## Environment acceptance

The environment is accepted only when the required executables are available and
the collector records their versions. Missing P4, BMv2, Mininet, tcpdump, or
iperf3 commands are blocking failures.
