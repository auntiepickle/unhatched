**What this changes**


**How it was tested on hardware**
(device, ESPHome version, what you played/pressed/watched; see docs/development.md for the checklist)

**Checklist**
- [ ] `esphome config` and `esphome compile` pass for `hatch-rest.yaml` and `hatch-rest-minimal.yaml` (if the firmware changed)
- [ ] No LED `max_power` raised, no firmware writes outside `/Playtime/` on the card, `use_apll` left off
- [ ] Changes under `components/speaker/` are minimal and marked `HATCH PATCH`
- [ ] Docs updated and a line added to `CHANGELOG.md` under "Unreleased"
- [ ] No secrets, keys, images or Hatch media included
