# Pre-flight, 2026-10-30 (not a release candidate)

The rows of the [release test plan](../release-test-plan.md) that need no device, run early on `master` to find
problems before the real run. Nothing here counts towards a release; the real run repeats every row on the
tagged candidate.

- **Commit:** `ee1ca43` (the firmware build: `eb06b8b`), fresh clones, ESPHome 2026.7.4, esptool 5.3.1, Home
  Assistant test harness 2026.10.4. The port branch's five configs also validate on ESPHome 2026.10.1.
- **Not run:** everything that needs the device, Home Assistant or a spare board.

| ID | Result | Note |
|---|---|---|
| BI1 | pass | `unhatched.yaml` alone, and `hatch-rest.yaml`, `hatch-rest-minimal.yaml`, `hatch-rest-ble.yaml` with `secrets.yaml.example` (throwaway key) |
| BI2 | pass | Fresh clone of `eb06b8b` (with `components_source`): OTA image 1,331,152 bytes, factory 1,396,688; RAM 36.5 %, flash 16.4 %. Same symbols as the 16:07 build apart from the OTA component's id (`ota_esphome`, from the config split), which accounts for the 16 bytes. The minimal image (step 4): factory 1,015,616, OTA 950,080 |
| BI7 | partial pass | From a fresh clone: secrets from the example, every `esphome config`, the step 4 compile, and the factory image at the path the README gives (`.esphome/build/nursery-hatch/build/firmware.factory.bin`). The wiring, backup and flashing steps need hardware |
| I2 | not run | hassfest runs in CI after the next push. A hand check against its rules for custom integrations (manifest keys and order, imported components, service strings, icon sizes) found nothing. The HACS action needs the public repository |
| X1 | pass, 2 notes | No names, MACs, serials, shares or VPN addresses in tracked files. Notes: the scripts default `HATCH_HOST` to the household's private address `192.168.1.4` (harmless; the show container relies on it, so change it only together with a show deploy); the Home Assistant export still names `Cutter Playtime status` (the export is re-scrubbed with the core/extras split) |
| X2 | pass | 186 files; no images except the integration's two brand icons; `dumps/` holds text only (eFuse summary with the MAC masked, partition table, card listing, a ddrescue map, the stock boot log) |
| X3 | pass after fix | All relative links and anchors resolve. One dead external link (AES TD1008 PDF) replaced with a citation. Sites that refuse scripted requests (FCC ID, CDC, AAP, Hatch help) still need a check in a browser at release |
| X4 | open | `LICENSE` present. `CHANGELOG.md` has only Unreleased; the 0.1.0 section and release notes come at release |

## CI steps, run by hand

| Step | Result |
|---|---|
| Integration tests (`pytest`) | 9 passed |
| Conductor tests | 49 run, OK, 4 skipped (no `extracted/` in a clean clone) |
| `compileall` over every Python folder | OK |
| `bash -n` on every script | OK |

## Fixed during the pre-flight

- README known issues now cover every open issue that a user can run into (#10, #17, #11/#33, #38, #40/#41,
  #34, #9), with a link to [ISSUES.md](../ISSUES.md).
- Test plan D1 and BI3 expected the last `Sound` to resume after a reboot; the firmware boots with `Sound` Off
  by design (light and `Clock Display` are restored). The rows now say so.
- The component source is the substitution `components_source`; BI9 added for a config that pulls the package
  from GitHub.
