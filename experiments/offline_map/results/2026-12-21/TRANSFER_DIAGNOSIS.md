# Internal-flash transfer timeout diagnosis

## Scope

Read-only host/protocol investigation after commit `0a3ab27`. No device file
writes, removals, firmware deployment or benchmark rendering in this diagnosis.
The SD slot is empty by user confirmation. External power is in use, but no
supply-rail measurement is available.

## Two different timeout mechanisms

1. Latest copy: the agent terminal killed the command after its explicit
   30,000 ms total runtime limit. Progress reached 54%; subsequent stat reported
   70,912 bytes, exactly 277 chunks of 256 bytes. No `mpremote` EOF error or
   brownout was observed in that attempt.
2. Earlier attempts: `timeout waiting for first EOF reception` came from
   `mpremote` waiting for a raw-REPL command completion marker. Separately, a
   temporary-file write emitted a brownout message. These are not explained
   conclusively by the latest total-runtime timeout.

## Installed transfer implementation

Inspected the installed package with Python `inspect`, not an assumed current
upstream version:

- `/usr/bin/mpremote`, package version **0.4.0**.
- Implementation: `/usr/lib/python3/dist-packages/mpremote/pyboard.py`.
- `Pyboard.fs_put` defaults to **256-byte chunks**.
- Each chunk becomes `w(<repr(bytes)>)`, sent and executed as a separate
  raw-REPL command; it waits for command completion before the next chunk.
- The 129,656-byte pack requires **507 chunk commands**, plus open/close.
- Binary payload becomes an escaped Python literal, often much larger than
  256 bytes. Raw-paste flow control adds handshakes.
- `exec_raw` defaults to `timeout=10`; `follow` raises the first-EOF error
  when the completion marker is not received. Its polling timeout is not the
  same as the terminal's overall elapsed-time budget.
- Host kernel identifies **WSL2**, with the device exposed as `/dev/ttyACM0`.
  USB forwarding/serial scheduling may contribute latency, but this experiment
  does not isolate those components or prove that WSL is the root cause.

## Read-only measurements on the physical device

Using the installed `Pyboard` transport, raw REPL and monotonic host timing:

| Probe | Samples | Median | Maximum |
| --- | ---: | ---: | ---: |
| Tiny `print(1)` commands | 24 | 19.99 ms | 20.49 ms |
| `len(<actual 256-byte map payload literal>)`, no flash writes | 24 | 99.99 ms | 104.87 ms |

Payload samples were bytes 512 through 6655 of the actual 1 Hz pack, divided
into 256-byte chunks. Mean command length was **744.8 bytes**; raw-paste remained
enabled. The test did not perform actual file writes. Projecting the observed
mean payload-command time over 507 chunks gives **50.79 seconds**, excluding
flash-write time and setup/close. This is an estimate, not a measured complete
upload duration. Sample composition can vary across the full pack.

Read-only stat still reported the partial pack at **70,912 bytes**. The latest
transfer's progress and payload-only timing are consistent with steady but
slow protocol transfer, rather than establishing a storage stall. Roughly
51 seconds of protocol work alone exceeds the 30-second host limit.

## Conclusion and next test

The latest timeout is best explained by an insufficient host time budget for
this old, small-chunk, escaped-literal transfer protocol. It is not evidence
by itself of flash corruption, insufficient capacity or a new brownout.
Earlier EOF/brownout incidents remain distinct and unresolved.

Next controlled test: with user approval, retry the same small pack using a
120-second total limit, retaining elapsed time and errors, then verify exact
size and full byte-for-byte readback before rendering. Stop on any actual
write error or brownout. A readback also uses serial transport and should get
its own adequate limit. Do not combine transfer and benchmark into one short
budget. Only after verification run 1 Hz/5 Hz tests, labeling storage latency
as internal flash rather than SD.

No dependency upgrade, chunk-size change or serial setting change is justified
by these observations alone. Diagnose/measure changes separately if needed.
