# Troubleshooting

## `p4c-bm2-ss` not found

```bash
command -v p4c-bm2-ss
echo "$PATH"
```

Install or activate the laboratory's approved P4 toolchain. Do not substitute an
unknown compiler version without recording it.

## BMv2 CLI cannot connect

```bash
ps -ef | grep simple_switch
ss -ltnp | grep 9090
cat results/runtime/s1.log
```

Confirm the switch started with the configured Thrift port.

## Stale Mininet state

```bash
sudo scripts/cleanup_trial.sh --force
sudo mn -c
```

## Host namespace not found

```bash
pgrep -af 'mininet:h1|mininet:h2|mininet:h3'
```

Inspect `results/trials/<trial>/logs/topology.log`.

## Ping fails

Check:

```text
host IP and prefix
static routes
static neighbour entries
forwarding table entries
switch port mapping
checksum verification
```

Dump the table:

```bash
echo "table_dump MyIngress.ipv4_lpm" |
  simple_switch_CLI --thrift-port 9090
```

## Register reset fails

Inspect:

```text
state/reset_commands.txt
state/reset_cli_output.txt
state/reset_verification.json
```

A reset failure invalidates the trial. Do not continue by manually editing only
one source index.

## Counter reset command rejected

The installed `simple_switch_CLI` may differ. Preserve the CLI output, confirm
the supported command syntax, and update the automation only after documenting
the toolchain version.

## Empty PCAP

```bash
ip link show s1-eth1
ip link show s1-eth2
ip link show s1-eth3
ps -ef | grep tcpdump
```

Confirm tcpdump started after the topology and before traffic.

## Scapy permission error

Run the trial through the provided root runner. Avoid running only the generator
with ordinary-user privileges inside a Mininet namespace.

## iperf3 connection refused

Confirm the h2 server started and that no previous iperf3 process owns the port:

```bash
pgrep -af iperf3
```

## Analyzer read errors

Inspect:

```text
logs/analyzer.log
logs/telemetry_cli_errors.log
telemetry_validation.json
```

Lower the polling frequency if CLI round-trip time exceeds the requested
interval. Report the achieved cadence rather than the requested cadence.

## Trial has `FAILED`

Read:

```text
failure_reason.txt
logs/
state/
```

Do not rename `FAILED` to `COMPLETE`.

## Analysis excludes a trial

Inspect:

```text
results/analysis_reports/trial_validation_report.csv
```

Correct missing evidence or rerun the experiment. Do not manually change an
invalid trial's classification.
