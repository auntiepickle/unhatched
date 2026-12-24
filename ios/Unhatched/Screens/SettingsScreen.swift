import SwiftUI

/// The Hatch's settings. Those of the app are in SettingsView.swift.
struct SettingsScreen: View {
    let device: Device
    @Environment(AppModel.self) private var model

    var body: some View {
        let state = device.state
        List {
            Section {
                if state.has(ID.schedule) { LinkRow(name: "Schedule", detail: scheduled, screen: .schedule) }
                LinkRow(name: "Clock", detail: state.isDark ? "Off" : FaceGroup.label(state.value(ID.face, or: "Clock")), screen: .clock)
                LinkRow(name: "Scenes", detail: ownScenes, screen: .scenes)
                if state.has(ID.zone) { LinkRow(name: "Time zone", detail: zone, screen: .zones) }
                LinkRow(name: "Music", detail: model.shelf?.reply?.source?.name ?? "", screen: .music)
                if let packs = model.packs, packs.reply != nil {
                    LinkRow(name: "Sound packs", detail: packs.packs.isEmpty ? "Add one" : "\(packs.packs.count)", screen: .packs)
                }
                LinkRow(name: "Buttons", screen: .buttons)
                LinkRow(name: "This Hatch", detail: state.hasUpdate ? "Update ready" : "", screen: .hatch)
                    .accessibilityIdentifier("more-settings")           // for the UI tests
            }
            .asRows()
            Section {
                Button { model.sheet = .settings } label: { Text("App settings").foregroundStyle(Color.bright) }
            }
            .asRows()
        }
    }

    private var scheduled: String {
        let state = device.state
        guard state.isOn(ID.schedule), let bed = state.minutes(ID.bedtime), let up = state.minutes(ID.wakeTime) else { return "Off" }
        return "\(DayTime.text(bed)) to \(DayTime.text(up))"
    }

    private var ownScenes: String {
        let count = device.scenes.filter { !HatchScene.isBuiltIn($0.name) }.count
        return count > 0 ? "\(count) of your own" : ""
    }

    private var zone: String {
        switch device.zoneQuestion {
        case .none: "Same as here"
        case .never: "Not set"
        case .other: "Another one"
        }
    }
}
