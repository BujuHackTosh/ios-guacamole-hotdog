# HD1911 stock boot DTB / DTBO validation

**Device:** OnePlus 7T Pro HD1911 (`hotdog`, SM8150-AC / Snapdragon 855+)

**Evidence:** the user's stock `boot_b` and `dtbo_b` partition dumps, captured from the phone. The `adb dd` output included a short textual completion message after each raw partition; analysis used only the exact partition byte lengths reported by fastboot:

- `boot_b`: 100,663,296 bytes (96 MiB)
- `dtbo_b`: 25,165,824 bytes (24 MiB)

The binary partition dumps are deliberately not committed to this repository.

## Bootloader-selected device-tree pair

The phone reported `ro.boot.dtb_idx=12` and `ro.boot.dtbo_idx=5`. The embedded boot-image DTB bundle contains 20 base DTBs; the selected base candidate is entry 12. The selected DTBO table entry is 5.

| Field | Base DTB 12 | DTBO 5 |
| --- | --- | --- |
| FDT version | 17 | 17 |
| FDT size | 453,522 bytes | 320,513 bytes |
| Nodes | 2,976 | 1,462 |
| Properties | 13,635 | 7,869 |
| `qcom,board-id` | `<0x00000008 0x00000000>` | `<0x00000008 0x00000000>` |
| `oplus,dtsi_no` | `0x00004d59` (`MY`) | `0x00004d59` (`MY`) |
| `oplus,pcb_range` | `<0x00000000 0x00000037>` | `<0x0000000c 0x00000037>` |
| Root `model` | `Qualcomm Technologies, Inc. SM8150 v2 SoC` | `SM8150 MTP 19801 EVT PVT DVT` |
| Root `compatible` | `qcom,sm8150` | `qcom,sm8150-mtp`, `qcom,sm8150`, `qcom,mtp` |

The base and overlay agree on board ID and OnePlus DTSI number, and share `qcom,sm8150` as a root compatible. The overlay's PCB range is narrower than the base DTB's range. This is strong evidence that DTB 12 and DTBO 5 are the intended pair for this handset; it is not, by itself, proof that a merged tree has been applied by the bootloader.

## Overlay fixup validation

DTBO 5 contains 125 overlay fragments and an external `__fixups__` table with 241 symbols and 723 fixup locations. All 241 symbols are present in base DTB 12's `__symbols__` table. The validator checks that each referenced overlay node/property/offset exists and that the board identity properties match.

Run:

```sh
python3 tools/validate_dtbo_pair.py base_12.dtb overlay_05.dtbo
```

Expected key result:

```text
board-id: 0x00000008 0x00000000 (base/overlay match)
oplus,dtsi_no: 0x00004d59 (base/overlay match)
external fixups: 241 symbols, 723 locations; all resolve in base __symbols__
```

To validate and merge on a Linux host with Device Tree Compiler installed:

```sh
tools/merge_dtbo_pair.sh base_12.dtb overlay_05.dtbo hotdog-merged.dtb
```

The merge helper first runs the validator, then invokes `fdtoverlay` and decompiles the result with `dtc`. It is host-side only and does not interact with the phone. The validator alone does **not** apply the overlay or serialize a merged DTB.

## Important limitation: RAM map

The extracted base DTB's `/memory/reg` property is 16 zero bytes. Therefore this raw base DTB cannot be used as evidence for the phone's physical RAM ranges or to validate the fixed `--highmem` / `--ram5g` windows in `tools/mkadt.py`. The bootloader may populate or replace memory information at runtime, but that has not been established by these files. Do not change the XNU memory map based on this DTB extraction alone.

## Checksums

SHA-256 of the exact extracted entries:

- Base DTB 12: `e5df5aa1ed2857abfbd43e1cfd4223e6c76ea46669f19b8b1d87f21b368b324f`
- DTBO 5: `86bc505908b04d44910a65a0dd793ed1f11c29aec7c5a84f0d69f1128b5756b6`

## Next engineering step

Apply DTBO 5 to base DTB 12 using `fdtoverlay`, then extract the merged display, memory, reserved-memory, UFS, SPMI/PMIC, GPIO, Wi-Fi, GPU, and camera nodes. Compare those values with the assumptions in `docs/hotdog.md` and `tools/mkadt.py`. Keep any values that cannot be proven from the merged tree marked as unverified until checked against the live handset.
