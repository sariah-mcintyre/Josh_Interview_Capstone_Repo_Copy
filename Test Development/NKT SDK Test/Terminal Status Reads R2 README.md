# Terminal Status Reads R2

Read-only terminal monitor for the NKT Koheras BASIK lasers. Every 2 s it prints the columns of NKT CONTROL's module table for each laser, except Power and Status (see the [appendix](#appendix-why-power-and-status-are-left-out)). It only reads registers, so stopping it with Ctrl+C or by closing the terminal is always safe.

*Team 35, 2026-12-09. Tested on the lab PC with five BASIKs at addresses 1–5 on COM7.*

```
py "Terminal Status Reads R2.py"
```

## Polling

| Poll | When | Takes (5 lasers) |
|---|---|---|
| Status read: 14 registers from each laser | Every 2 s | about 1.2 s |
| Bus scan: module type at addresses 1–160 | At start-up, then at most every 10 s while a laser is missing | about 3.2 s |

The port is opened without the DLL's auto-scan or live mode, so the DLL does no polling of its own (DLL 5.1.5.6).

## Documentation for each poll

| Column | Register | Source |
|---|---|---|
| Reference WL | 0x32, U32, 0.1 pm | SDK 6.7, 33.txt |
| Actual WL | 0x32 + 0x72 | SDK 6.7 |
| WL offset setpoint | 0x2A, S16, 0.1 pm | SDK 6.7, 33.txt |
| Actual WL offset | 0x72, S32, 0.1 pm | SDK 6.7, 33.txt |
| Power input (mW) | None. Left blank, as in CONTROL | 33.txt has no such register |
| Power setpoint (mW) | 0x22, U16, 0.01 mW | SDK 6.7, 33.txt |
| Actual power (mW) | 0x17, U16, 0.01 mW | SDK 6.7, 33.txt |
| Power setpoint (dBm) | 0xA0, S16, 0.01 dBm | SDK 6.7, 33.txt |
| Actual power (dBm) | 0x90, S16, 0.01 dBm | SDK 6.7, 33.txt |
| Emission | 0x30, U8: 0 = grey, 1 = red | SDK 6.7, 33.txt; colours CONTROL 3.2.1 |
| Interlock | 0x66 bit 1 "Interlock off": set = red, clear = green | SDK 6.7, 33.txt; colours CONTROL 3.2.1 |
| Error code | 0x67, U8, blank when 0 | SDK 6.2; code list in 33.txt |
| Module Serial | 0x65, text | SDK 6.2 |
| FW Version | 0x64, text from byte 2 | SDK 2.2; SDK example BASIK_K1x2.py |
| Module Temp | 0x1C, S16, 0.1 °C | SDK 6.7, 33.txt |
| User Text | 0x8D, text | SDK 6.7, 33.txt |
| *Port check, each cycle* | getPortStatus = 10, "open and ready" | DLL 5.1.5.12, 5.1.4.8 |
| *Bus scan* | deviceGetTypeV2 (register 0x61) at addresses 1–160 on each Silicon Labs USB COM port. Keeps types 0x33 (BASIK) and 0x36 (BASIK MIKRO). | SDK 1 and 2.2 "Address scan"; DLL 5.1.5.51; Module types.txt |

The documents are in the NKT SDK folder, `C:\Users\Public\Documents\NKT Photonics\SDK`, with a copy in `J:\groups\t35capston26\NKT ref docs\SDK`:
- **SDK**: `SDK Instruction manual.pdf`
- **DLL**: `NKTPDLL\NKTPDLL Reference manual.pdf`
- **33.txt**, **Module types.txt**: `Register Files`
- **BASIK_K1x2.py**: `Examples\DLL_Example_Python`
- **CONTROL** is elsewhere: `C:\Program Files (x86)\NKT Photonics\CONTROL\manual\NKT Photonics CONTROL - Instruction Manual.pdf`

## Appendix: why Power and Status are left out

CONTROL's module table has Power and Status columns, and the BASIK trays have matching LEDs. No NKT document on the lab PC says which register drives either one. On 2026-12-09 we searched the SDK, DLL and CONTROL manuals and every SDK register file on C: and J:, and found no BASIK product manual. So R2 shows only the Emission and Interlock indicators.

**Status: inferred, not used**
- CONTROL 3.2.1 says the indicator follows the Status LED on the module: red = module enable signal low, yellow = module not stable (frequency tuning), green = module stable.
- The inference: two bits of 0x66 have matching names. Bit 4 "Module disabled" would give red, bit 13 "Fiber laser temperature settling" would give yellow, and anything else green.
- Why it isn't used:
  - No document confirms the match. It rests on the bit names alone.
  - It fails on real readings. Status is orange with the interlock off and green with it on. 0x66 read 0x0000 with the interlock on and 0x0002 (only bit 1, "Interlock off") with it off, and the inference gives green for both.
  - What we see matches the Interlock column, so a Status column would add nothing.

**Power: not used**
- No NKT document mentions a BASIK Power LED or indicator. CONTROL 3.2.1 names only the Interlock and Status LEDs.
- The supply voltage (0x1E, about 12.1 V) and 0x66 bit 5 "Supply voltage low" can be read, but no document links them to the Power LED.
- Why it isn't used: it is undocumented, and it would add nothing. A laser that answers is powered, and one that doesn't is already listed as "no response".

To add either column, get the register and its colour coding from NKT support or the BASIK product manual.
