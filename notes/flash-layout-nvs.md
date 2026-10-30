# Flash layout, OTA scheme and NVS contents (fw 7.1.641, static RE of the app image)

Source: `analysis/riot.elf` / `firmware/riot_DFU_7_1_641.bin` (app-only OTA image, IDF v5.5.4,
app-desc version string `X.711.641-dirty`, project `riot`, built Sep 11 2026) plus the boot log
`extracted/Debug-1.lines`. The image contains **no partition table**, so every flash *offset*
below is either from the boot log or inferred; the partition table itself must be read from the
16 MB dump at 0x8000 (see §6). Addresses are image vaddrs; "fn" = `entry` of a function.

Legend: **P** = proven (immediate / literal / string read from the binary or printed by the device),
**I** = inferred.

## 1. Partitions the app looks up

The app uses stock `esp_partition_find_first(type, subtype, label)` = fn 0x400e45ec (P: thin wrapper
around `esp_partition_find` 0x400e4590 + `esp_partition_get` + iterator release).

| Label / selector | type, subtype passed | Purpose | Evidence | Conf. |
|---|---|---|---|---|
| `samples` | type **1 (DATA)**, subtype **0xff (ANY)**, label `"samples"` @0x3f401d80 | 8 MiB audio sample cache; **also the crash-dump area**: IDF `esp_core_dump_flash` is patched to look up `(1, 0xff, "samples")` (fn 0x400db9f8, site 0x400dba12..18: `movi a11,255; movi a10,1; l32r a12,"samples"`), and Hatch's own `crashdump` module does the same (fn 0x4013dd10, site 0x4013dd3d..45). Boot log: `crashdump: Found partition 'samples' @ 800000 8388608 bytes` → **0x800000, 8 MiB**. | P |
| `factory` | type **0 (APP)**, subtype **0x20 (= ESP_PARTITION_SUBTYPE_APP_TEST)**, label `"factory"` @0x3f4103a9 | Validated at boot (`partition_app_validity_check: Checking validity of partition "factory"` → `Image hash is valid`). Caller fn 0x4010a878: `movi.n a10,32; l32r a11,"factory"` → fn 0x401d0bd4 which does `find_first(0, a2=32, a3="factory")` (0x401d0bd7..e1). The subtype 0x20 is odd for a label "factory" (normally 0x00) but it is what the code passes and the lookup succeeds on the device, so the table must contain `factory, app, test(0x20)`. | P (args) / I (why) |
| OTA slots (`ota_0`/`ota_1`) | `esp_ota_get_next_update_partition(NULL)` = fn 0x40181750 (P: loops `find_first(0 /*APP*/, subtype 0x10.., NULL)` — `movi.n a6,16` @0x4018175c) | Target of the OTA writer (§2). Error string if absent: `Passive OTA partition not found!` @0x3f40fd7b. Two slots is inferred from the revert logic which treats "next update partition" as "the previous image". | P (mechanism) / I (count = 2) |
| `otadata` | type 1, subtype 0 via IDF `esp_ota_ops` (strings `not found otadata`, `mmap otadata filed`, `esp_ota_ops` tag @0x3f41dd80) | Boot selection; written by `esp_ota_set_boot_partition` = fn 0x4018169c. | P |
| `nvs` | default label `"nvs"` @0x3f4096bb used by `nvs_flash_init` (fn 0x400e6304) and `nvs_open` (fn 0x400e63bc) | All app settings, Wi-Fi creds, **AWS device cert + private key** (§3). No `nvs_open_from_partition` / custom NVS label anywhere — every wrapper calls the 3-arg `nvs_open(ns, mode, &h)`. | P |
| `phy_init` | label `"phy_init"` @0x3f42b342 (IDF phy component, fn 0x401db238) | RF calibration data (IDF standard). | P (looked up) |
| `coredump` (IDF default label) | **not used** — the IDF coredump code was modified to use `samples` (above). No `"coredump"` label string exists in the image. | P |

No other custom labels: the only partition-ish strings are the ones above (`storage`, `spiffs`,
`riot`-as-label etc. do not occur; `riot` @0x3f400050 is just the app-desc project name).

Inferred 16 MB map (I): bootloader 0x1000, table 0x8000, then `nvs`, `otadata`, `phy_init`,
`factory`(test), `ota_0`, `ota_1` in the low 8 MB (the app is 2.36 MB, so three ~2.5 MB app slots
fit below 0x800000), and `samples` = 0x800000..0xFFFFFF. **Read the real table tomorrow.**

### `samples` internal layout (for the dump)
- IDF core dump at the start of the partition (`esp_core_dump_flash`: `Found core dump %d bytes in flash @ 0x%x`), plain text (`core dump partition is plain text` warning path exists).
- Hatch crashdump header at **partition + 0x41000** (fn 0x4013dd10: `movi a11,65; slli a11,a11,12` → reads 64 bytes at +0x41000), magic word `0xBEEF0000` or `0xBEEF0001` (check `a8 + 0x41110000 < 2`), CRC kept in NVS namespace `crashdumpcrc`, key `crashdump_crc32` (u32). Boot log: `Skipped logging old crashdump. Send command 'CDMP' to see it again`.
- The rest is the audio cache (see notes/sd-card-contents.md / audio-init.md).

## 2. OTA mechanism (P unless noted)

Task `OTA_task_main`; the actual installer is fn 0x40109ab8 (`ota_arbitrary_firmware` /
`ota_write_firmware_to_flash` / `ota_himem_firmware_into_flash` log tags).

1. Downloads `https://firmware.hatch.co/prod/riot/riot_DFU_<ver>.bin?f=g` (URL from the shadow
   `rF.u`, plus `%s&mac=%s&hw=%s`) with `esp_http_client`, trying server CA certs in the order
   1 = "AWS IoT Certificate", 3 = "Digicert Certificate", 4 = "S3 OTA Certificate"
   (fn 0x4010939c → `get_cert(id)` fn 0x40102928, see §3.2). The whole file is buffered in
   **himem/PSRAM** (`ota_download_firmware_to_himem`), SHA-256 checked (`ota_add_revert_information`),
   and a trailing "Hatch custom application structure" is looked for (absent in the public .bin →
   `...not found. Exiting to install firmware as is`).
2. Target = `esp_ota_get_next_update_partition(NULL)` (site 0x40109dd8..df, a10=0) → log
   `Writing to partition subtype %d at offset 0x%08lX` → `esp_partition_erase_range` +
   `esp_partition_write` in 4 KiB sectors → `Successfully wrote to partition subtype %d ...`.
3. Activation: `esp_ota_set_boot_partition(target)` (callx8 0x4018169c @0x4010a353; error string
   @0x3f40feec) then reboot. **Standard IDF two-slot OTA; the running app is in ota_0/ota_1, not in
   `factory`.** (I: `factory`/test is only hash-validated at boot, never booted by the app.)
4. OTA watchdog: NVS `NVSC/OTA` (u8) counts boots after an update (`ota_watchdog_init: NVS OTA
   watchdog count: 1`); reset to 1 after a successful install (site 0x40109c7f..8d); the
   `increm…`/`forcing restart` paths (fns 0x4010a444/0x4010a4d8) trigger a revert when it grows.
5. Revert (`check_if_we_can_revert` fn 0x401330cc, `_state_reset_internal` fn 0x40133238):
   `esp_ota_get_running_partition`, `esp_ota_get_next_update_partition(NULL)` = "previous",
   `esp_ota_get_state_partition`, `esp_ota_get_partition_description`, compare version strings
   against `"7.1.641"` @0x3f4018ae, then `esp_ota_set_boot_partition(prev)` and reboot ("GOODBYE.").
   The bootloader-level rollback (`Rollback to previously worked partition` @0x3f41ded9) is stock IDF.

Consequence for us: both OTA slots may hold bootable Hatch images (current + previous version);
`factory` holds a third (test) image. Flashing ESPHome into whichever slot `otadata` points at is
enough, but the safest path is: keep the full dump, write ESPHome as a single factory app with our
own table (see notes/flashing-procedure.md).

## 3. NVS contents

All Hatch access goes through thin wrappers (P, names from `__func__` strings @0x3f42e202..0x3f42e28c):

| fn | name | signature (a2..) |
|---|---|---|
| 0x400d9ba4 | `_nvs_read_blob` | (ns, key, buf, *len, flag) |
| 0x400da080 / 0x400da118 / 0x400da1b0 | `nvs_read_u32` / `nvs_read_u16` / `nvs_read_u8` | (ns, key, *out) |
| 0x400da248 | `nvs_read_str` | (ns, key, buf, len) |
| 0x400da308 | `nvs_remove_key` | (ns, key) |
| 0x400da3c8 / 0x400da470 / 0x400da51c | `nvs_store_u32/u16/u8` | (ns, key, val) |
| 0x400da5c8 / 0x400da674 | `nvs_store_str` / `nvs_store_blob` | (ns, key, ptr[, len]) |

Missing-key log: `W nvs_read_u8: (NVSC, IS_ENT1) not found` = `(namespace, key)`.
The device reports `NVS_STAT: V:1;U:393;F:2127;T:2520;N:7;CU:151` → **7 namespaces**, 151 entries
in `NVSC`. Namespaces found: `NVSC`, `crashdumpcrc`, `ACTION` (Hatch, P) + `dhcp_state`
(esp_netif, P: nvs_open caller 0x400fac80) + IDF `phy`, `misc`, `nvs.net80211` (strings present,
I: makes 7). Wi-Fi driver storage is RAM (`esp_wifi_set_storage(WIFI_STORAGE_RAM)` @0x3f417e88),
so `nvs.net80211` should be empty/absent.

### 3.1 Namespace `NVSC` (Hatch main config) — key → type → purpose

| Key | Type | Purpose / evidence | Conf. |
|---|---|---|---|
| `PEM` | blob | **AWS IoT device certificate (PEM)**. Written by `JSON_interpret` fn 0x4010417c ("Got PEM", site 0x40104891 → fn 0x4010383c → `nvs_store_blob("NVSC", key, …)`), read by fn 0x40102974 (`type 1 → read_nvs_data("PEM")`, via 0x400da76c → `_nvs_read_blob("NVSC", …)`). | P |
| `PRV` | blob | **AWS IoT device private key (PEM)**. Same paths (`Got Private Key`, `type 2 → "PRV"`). Also used as the "factory state" marker: the `SFACTORY` console command (fn 0x4011b3d0 → `set_factory` 0x400db274) overwrites it with the 4-byte blob `"ABC\0"`, and fns 0x400db06c/0x400db1d4 read `PRV` to test that. | P |
| `PUB` | blob | Device public key (`Got Public Key`). Deregistration (`state_dereg_reboot` fn 0x40135b50) overwrites PUB/PRV/PEM with the 31-byte string `123456789012345678901234567890`, clears Wi-Fi creds and sets `CERT_VALID`=0. | P |
| `CERT_VALID` | u8 | "certs valid" flag (`NVS certs valid = %u`); erased by `CERT_VALID_KEY erased` path (fn 0x4011b5cc → `nvs_remove_key`). | P |
| `OWN` | u8 | owned/onboarded flag (fns 0x400da834 read / 0x400db044 store). | P |
| `WFS`, `SSID2`, `SSID3` | str | Wi-Fi SSID, slots 0..2 (pointer table @0x3f4845ac, `store_wifi_ssid` fn 0x4011f1a0). | P |
| `WFP`, `PASS2`, `PASS3` | str | **Wi-Fi password, plaintext**, slots 0..2 (table @0x3f4845a0, `store_wifi_password` fn 0x4011f1d8 → `nvs_store_str`). The literal `"A"` is the "empty" placeholder written when a key is missing. | P |
| `IS_ENT1..3` | u8 | slot is WPA-Enterprise (table @0x3f484564). | P |
| `CERT_V1..3` | u8 | EAP server-cert validation flag per slot (table @0x3f484558). | P |
| `IDENT1..3`, `USER1..3`, `E_PASS1..3` | blob (155 B) | EAP identity / username / password per slot (tables @0x3f484570/88/7c). Stored through fn 0x4011f2d8 which runs the plaintext (≤127 B) through fn 0x401d54e8 producing len+28 bytes → **encrypted, not plaintext** (I: 28 B overhead = nonce + tag; key material from the eFuse BLK3 "salt" mentioned @0x3f42ab4a). | P (blob) / I (crypto) |
| `E_PIN1..3` | blob (66 B) | pinned EAP server-cert key fingerprint per slot (table @0x3f48454c, `cert pin for slot %u`). | P |
| `CONN1..3` | u32 | last-connected timestamp per slot (`wifi_creds_store_wifi_connection_time`, table @0x3f484594). | P |
| `WIFI_RST` u8, `WIFI_RST_CNTR` u16 | | Wi-Fi soft-reset flag / counter (`get_wifi_disc_NVS`). | P |
| `OTA` | u8 | OTA watchdog boot counter (§2). | P |
| `BO` u32, `TIME` u32 | | brownout flag + last brownout time (`get_brownout_NVS`, fn 0x400e2c88). | P |
| `NLR`,`NLG`,`NLB`,`NLW`,`NLI` | u16 | nightlight colour R/G/B/W and intensity (`global_load_nvs: Reading Nightlight Values From NVS`; fns 0x400db090 read, 0x40134b64 store). | P |
| `STR_BRIGHT` | u32 | clock display brightness (0..65535; log `returning brightness 655`; fn 0x40135820 read / 0x401351ec store). | P |
| `DISP_FLAG` | u16 | display flags (`disp flags are 0`; fns 0x401357c8 / 0x401351ec). | P |
| `TZO`, `TZP` | str | Olson and POSIX timezone strings (`set_olson_timezone` fn 0x4011bf20). | P |
| `AUTH_KEY` | u32 | REX auth key (fns 0x40135a2c / 0x401359d8). | P |
| `SESSION_ID` u32, `SESSION_ID_VER` str/u32 | | logging session id (fn 0x4011e734). | P |
| `LOG_BITS` u32, `SD_LOG_PTR` u32 | | log level bitmask, SD log write pointer (fns 0x4011c854.., 0x4011cad4). | P |
| `NUL` | str | written by fn 0x4011c39c (purpose unclear). | P (key) |

### 3.2 Where the certificates really are (decision for the dump)

- **Device identity (AWS IoT cert + private key + public key): NVS partition, namespace `NVSC`,
  blob keys `PEM`, `PRV`, `PUB`.** They are provisioned at onboarding over **BLE** (JSON with
  PEM/PRV/PUB, `send WSS first` provisioning session, `process_BLE_shadow_delta`) and never leave
  the app image. Nothing identity-like is baked into rodata: a scan of the 161 base64 `MII…`
  strings shows only CA certificates.
- **Server CAs baked into rodata (P, fn 0x40102928 `get_cert(id)`):** id 1 → PEM @0x3f4465a7
  (`MIIEdTCCA12gAwIBAgIJAKcOSkw0grd/…` = Starfield Services Root CA G2, used for AWS IoT ATS
  endpoints), id 2 → @0x3f445bbf (`MIIDQTCCAimgAwIBAgITBmyfz5m/jAo54vB4ikPmljZbyjANBgkqhkiG9w0BAQsF…`
  = Amazon Root CA 1), id 3 → @0x3f446068 (`MIIDrzCCApegAwIBAgIQCDvgVpBCRrGhdWrJWZHHSjANBgkqhkiG9w0BAQUFADBh…`
  = DigiCert Global Root CA), id ≥4 → S3 OTA cert. Plus the full Mozilla CA bundle
  `##.## Bundle of CA Root Certificates` @0x3f446c10..0x3f480170 attached with `esp_crt_bundle_attach`
  (fn 0x401029a4 → 0x401814b0) for EAP TOFU.
- Not in a separate partition: no cert/key partition label exists and no `esp_partition_read` of
  PEM data was found.

### 3.3 Namespaces `crashdumpcrc` and `ACTION`

| ns | key | type | purpose |
|---|---|---|---|
| `crashdumpcrc` | `crashdump_crc32` | u32 | CRC of the crashdump stored in `samples`+0x41000 (fn 0x4013dd10). |
| `ACTION` | `DEBUG_LOCK` | u8 | debug-lock flag (`Debug Lock Set`, fn 0x4012dfd0); one more computed key (u8) in the same fn. |

## 4. NVS encryption?

Nothing in the app decides this (NVS encryption is a partition-table flag + key partition
`nvs_key`, handled by IDF). No `nvs_key`/`nvs_keys` label string exists in the image and the IDF
`nvs_flash_init` path used is the plain one (`nvs_flash_init_partition("nvs")`), so **NVS is most
likely plaintext (I)**. Flash encryption itself would be visible in the bootloader log / eFuse
(`FLASH_CRYPT_CNT`); the app log gives no hint either way. Verify with `espefuse.py summary`
before reading the dump; if the dump is not gibberish at the NVS offset it is plaintext.

## 5. Wi-Fi credentials summary

Stored in `nvs` partition → namespace `NVSC` → **plaintext strings** `WFS`/`WFP` (slot 0),
`SSID2`/`PASS2`, `SSID3`/`PASS3` (up to 3 networks), sorted by `CONN1..3` last-connected time
(`wifi_creds_sort_wifi_credentials`). Enterprise fields are encrypted blobs (§3.1). The ESP-IDF
`nvs.net80211` namespace is not used (RAM storage).

## 6. What to do with the 16 MB dump

1. Do **not** assume `nvs` is at 0x9000. Read the table: `esptool.py -p /dev/ttyUSB0 read-flash 0x8000 0xc00 ptable.bin` (or slice `dump[0x8000:0x8c00]`), then
   `python $IDF_PATH/components/partition_table/gen_esp32part.py ptable.bin` → CSV with real
   offsets/sizes of `nvs`, `otadata`, `phy_init`, `factory` (type app, subtype test), `ota_0`,
   `ota_1`, `samples`. Expect `samples` at 0x800000 / 0x800000 bytes.
2. Slice the `nvs` partition and dump it with the IDF tool:
   `python $IDF_PATH/components/nvs_flash/nvs_partition_tool/nvs_tool.py nvs.bin -d all`
   (or `--dump blobs`). Look in namespace `NVSC` for `PEM` / `PRV` / `PUB` (blob → the PEM text
   is directly readable), `WFS`/`WFP`/`SSID2`/`PASS2`/`SSID3`/`PASS3` (str), `CERT_VALID`, `OWN`.
   Large blobs are split into `BLOB_IDX` + `BLOB_DATA` chunks; the tool reassembles them.
3. Read `otadata` (2 × 0x1000) to learn which `ota_x` slot is active (seq numbers), and compare the
   app slots with `firmware/riot_DFU_7_1_641.bin` (the active slot should match it byte-for-byte
   after the 0x20-byte app descriptor region; the other slot holds the previous version).
4. Optional: `samples` + 0x0 = IDF core dump, + 0x41000 = Hatch crashdump header (magic 0xBEEF000x).
5. Keep the full dump as the restore image (`write-flash 0x0 full.bin`), which brings back the
   cloud identity in NVS as well.

## 7. Open points / not proven

- Exact partition offsets and the real `factory` subtype (code passes 0x20; confirm from the table).
- Whether flash / NVS encryption is enabled (eFuse check).
- What fn 0x401d54e8 does exactly (AES-GCM-style encryption of enterprise creds is an inference).
- Purpose of `NUL`, the second `ACTION` key, and `read_str(NVSC, …)` in fn 0x40120384.

## REAL partition table — read from the UART boot log (2026-10-01, bench)
Captured on UART0 @115200 at power-up (`dumps/uart-boot-stock-20261001.log`). ROM: `ets Jul 29 2019`, `rst:0x1 (POWERON_RESET), boot:0x12 (SPI_FAST_FLASH_BOOT)`. 2nd-stage bootloader: **ESP-IDF v3.3-rc-1-g7cfe779ca-dirty** (much older than the v5.5.4 app → the bootloader is original/custom and never OTA-updated). SPI 40 MHz DIO, 16 MB. Chip ESP32-D0WD, 8 MB PSRAM.

| # | Label | Usage | Type | Sub | Offset | Length |
|---|---|---|---|---|---|---|
| 0 | nvs | WiFi data | 01 | 02 | 0x009000 | 0x014000 (80 KiB) |
| 1 | otadata | OTA data | 01 | 00 | 0x01d000 | 0x002000 |
| 2 | phy_init | RF data | 01 | 01 | 0x01f000 | 0x001000 |
| 3 | factory | **test app** | 00 | 20 | 0x020000 | 0x1e0000 |
| 4 | ota_0 | OTA app | 00 | 10 | 0x200000 | 0x300000 |
| 5 | ota_1 | OTA app | 00 | 11 | 0x500000 | 0x300000 |
| 6 | samples | data | 01 | ff | 0x800000 | 0x800000 |

`boot: Loaded app from partition at offset 0x200000` → the live app is in **ota_0**. This confirms the static findings (factory = subtype 0x20 TEST, two OTA slots, samples @0x800000) and corrects one guess: **nvs is 0x14000 long, not 0x6000**. The bootloader printed no secure-boot or flash-encryption lines and read a plaintext table (consistent with both being off; the eFuse read is still the gate). After ~6 s the app stops logging on UART (it switches to the SD-card debug log).

## What the 16 MB dump actually contains (2026-10-01, `backups/stock-flash-16MB-20261001.bin`, sha256 `<sha256 kept locally>`)
Validated offline: partition table identical to the UART boot log; every app image passes both its XOR checksum and its appended SHA-256.
| Region | Content |
|---|---|
| bootloader @0x1000 | 23,088 B, ESP-IDF v3.3-rc-1, checksum+sha256 OK |
| factory @0x20000 (subtype TEST) | project **`factory_boot`**, version **0.0.717**, IDF v3.3-rc-1, built Mar 30 2022 — the BLE recovery/firmware-upgrade app |
| ota_0 @0x200000 (**active**, otadata seq 0x61) | project `riot`, **X.711.642-dirty**, IDF v5.5.4, built **Sep 17 2026** — i.e. the unit OTA-updated itself to 7.1.642 after our static analysis of 7.1.641 |
| ota_1 @0x500000 (otadata seq 0x60) | project `riot`, X.711.641-dirty, built Sep 11 2026 — byte-length 2,412,112 = the image we analysed (`firmware/riot_DFU_7_1_641.bin`) |
| nvs @0x9000 (0x14000) | populated; contains namespace `NVSC` and the keys `PEM`, `WFS` (carved to `backups/nvs-stock-20261001.bin`, SECRET) |
Note: the pin map / RE was done on 7.1.641; the device now runs 7.1.642 (6 days newer). The previous slot still holds 7.1.641, so the analysed image is on the device too.

## Bootloader recovery logic (from `dumps/local/bootloader.bin` strings)
- Has IDF's **test-app boot** feature: `Detect a boot condition of the test firmware` / `Test firmware is not found in partition table` → a GPIO held at boot makes the bootloader start the TEST partition (`factory` = `factory_boot` 0.0.717).
- Custom Hatch addition: `RTC key set - skipping bootloader check and entering app.` → matches the app's RTC_SLOW_MEM 'SKIP' magic (notes/recovery-reset.md).
- IDF's **factory-reset** feature (the one that erases data partitions such as nvs) is **NOT compiled in** (no `Detect a condition of the factory reset` string). So the bootloader itself does not wipe NVS on the hold; whatever happens next is up to the `factory_boot` app (BLE GATT service + esp_ota write: "Firmware Upgrades Failed", "External flash download failure").
