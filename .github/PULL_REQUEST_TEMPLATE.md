**What this changes**


**How it was tested on hardware**
(device model, firmware and ESPHome version, what you played, pressed or watched; the checklist is in
[docs/development.md](https://github.com/auntiepickle/unhatched/blob/main/docs/development.md#what-to-test-after-a-change))

**Checklist**
- [ ] `esphome config` and `esphome compile` pass for `unhatched.yaml`, `hatch-rest.yaml` and `hatch-rest-minimal.yaml` (if the firmware changed)
- [ ] No LED `max_power` raised, no firmware writes outside `/Playtime/` on the card, `use_apll` left off
- [ ] Changes under `components/speaker/` are minimal and marked `HATCH PATCH`
- [ ] Integration changes: `python -m pytest` passes
- [ ] Docs updated and a line added to `CHANGELOG.md` under "Unreleased"
- [ ] No secrets, keys, images, backups or Hatch media included
