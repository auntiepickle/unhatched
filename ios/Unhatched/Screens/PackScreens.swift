import SwiftUI

/// The sound packs on the Hatch, and those to add. A tap on one that is there opens it: it is a playlist.
struct PacksScreen: View {
    let device: Device
    let packs: Packs
    @Environment(AppModel.self) private var model
    @State private var link = ""
    @State private var problem = ""
    @State private var isLooking = false
    @State private var removing: PacksReply.Pack?

    var body: some View {
        List {
            if packs.packs.isEmpty { nothing } else { here }
            ForEach(packs.collections.filter { isShown($0) }) { offered($0) }
            adding
        }
        .scrollDismissesKeyboard(.immediately)
        .task { await packs.watch() }
        .task { await packs.readCollections() }
        .onDisappear { model.shelf?.refresh() }         // a new pack is a new playlist
        .confirmationDialog("Remove \(removing.map { packs.title($0) } ?? "")?", isPresented: isRemoving, titleVisibility: .visible, presenting: removing) { pack in
            Button("Remove", role: .destructive) { Task { await packs.remove(pack.id) } }
            Button("Keep it", role: .cancel) {}
        } message: { _ in
            Text("Its stories are deleted from the Hatch's memory card. You can add the pack again.")
        }
    }

    private var isRemoving: Binding<Bool> { Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }) }

    /// A link to one pack has done its work when the pack is on the Hatch, or on its way.
    private func isShown(_ collection: PackCollection) -> Bool {
        collection.packs.count > 1 || !collection.packs.allSatisfy { isDone($0) }
    }

    private func isDone(_ offer: PackOffer) -> Bool { packs.pack(offer.id).map { $0.isWhole || $0.isUnderWay } ?? false }

    // MARK: - On the Hatch

    private var nothing: some View {
        Section {
            Points(verbatim: ["A sound pack is a set of stories or sounds. The Hatch keeps it on its own memory card.",
                              "It plays without the internet, also at bedtime."]
                   + (packs.collections.isEmpty ? ["No packs are built in yet. For now, add them with a link."] : []))
                .padding(.vertical, 4)
        }
        .asRows()
    }

    private var here: some View {
        Section {
            ForEach(packs.packs) { row($0) }
        } header: {
            Text("On the Hatch").textCase(nil)
        } footer: {
            if let free = packs.reply?.free { Text("\(PackWords.size(free)) free on the Hatch's card.") }
        }
        .asRows()
    }

    private func row(_ pack: PacksReply.Pack) -> some View {
        HStack(spacing: 12) {
            Button { open(pack) } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(packs.title(pack)).foregroundStyle(Color.bright)
                    Text(detail(pack)).font(.subheadline).foregroundStyle(Color.dim)
                    if pack.isUnderWay, pack.n > 0 { ProgressView(value: Double(pack.on), total: Double(pack.n)).tint(.coral).accessibilityHidden(true) }
                }
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .disabled(pack.on == 0)
            .accessibilityHint(pack.on == 0 ? "" : "Opens the stories")
            Menu {
                if pack.isUnderWay { Button("Stop loading", systemImage: "stop.circle") { Task { await packs.stop(pack.id) } } }
                if !pack.isUnderWay {
                    Button(pack.isPart ? "Load the rest" : "Look for changes", systemImage: "arrow.down.circle") { Task { await packs.addAgain(pack) } }
                }
                Button("Remove", systemImage: "trash", role: .destructive) { removing = pack }
            } label: {
                Image(systemName: "ellipsis.circle").font(.title2).foregroundStyle(Color.bright).frame(width: 44, height: 44).contentShape(Rectangle())
            }
            .accessibilityLabel("Options for \(packs.title(pack))")
        }
        .buttonStyle(.borderless)           // or a tap anywhere in the row would press both
    }

    private func open(_ pack: PacksReply.Pack) {
        model.shelf?.refresh()
        model.open(.playlist(pack.list))
    }

    private func detail(_ pack: PacksReply.Pack) -> String {
        let state = packs.state(pack)
        guard model.shelf?.reply?.bedtime == pack.list else { return state }
        return state.hasSuffix(".") ? state + " At bedtime." : state + ", at bedtime"
    }

    // MARK: - To add

    private func offered(_ collection: PackCollection) -> some View {
        Section {
            ForEach(collection.packs) { offerRow($0) }
            if collection.link != Packs.ours {
                TwiceButton { packs.forget(collection) } label: { isAsking in
                    ActionLabel(isAsking ? "Tap again to take it off the list" : "Take this link off the list", "minus.circle")
                }
            }
        } header: {
            Text(collection.packs.count == 1 ? "From a link" : collection.name).textCase(nil)
        }
        .asRows()
    }

    private func offerRow(_ offer: PackOffer) -> some View {
        let here = packs.pack(offer.id), hasRoom = packs.hasRoom(for: offer)
        return HStack(spacing: 12) {
            if let cover = offer.cover { Cover(address: cover, others: [], size: 56) }
            VStack(alignment: .leading, spacing: 2) {
                Text(offer.name).foregroundStyle(Color.bright)
                if let about = offer.about { Text(about).font(.subheadline).foregroundStyle(Color.bright) }
                Text(PackWords.about(offer)).font(.subheadline).foregroundStyle(Color.dim)
                if let from = [offer.by, offer.licence].compactMap({ $0 }).joined(separator: ". ").nonEmpty {
                    Text(from).font(.footnote).foregroundStyle(Color.dim)
                }
                if here == nil, !hasRoom, let bytes = offer.bytes, let free = packs.reply?.free {
                    Text("Needs \(PackWords.size(bytes)). \(PackWords.size(free)) free.").font(.subheadline).foregroundStyle(Color.bright)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityElement(children: .combine)
            if let here {
                if here.isWhole {
                    Image(systemName: "checkmark").foregroundStyle(Color.coral).frame(width: 44, height: 44).accessibilityLabel("On the Hatch")
                } else {
                    Text(here.n > 0 ? "\(here.on) of \(here.n)" : "Added").font(.subheadline).foregroundStyle(Color.dim).monospacedDigit()
                }
            }
            if !isDone(offer) {
                Button { Task { await packs.add(offer) } } label: {
                    Image(systemName: "plus.circle").font(.title2).foregroundStyle(Color.bright).frame(width: 44, height: 44).contentShape(Rectangle())
                }
                .disabled(packs.asking.contains(offer.id) || !hasRoom)
                .opacity(hasRoom ? 1 : 0.4)
                .accessibilityLabel(here == nil ? "Add \(offer.name)" : "Load the rest of \(offer.name)")
            }
        }
        .buttonStyle(.borderless)
    }

    private var adding: some View {
        Section {
            HStack {
                TextField("Link", text: $link, prompt: Text("Link to a sound pack").foregroundStyle(Color.dim))
                    .foregroundStyle(Color.bright)
                    .keyboardType(.URL)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .submitLabel(.go)
                    .onSubmit(look)
                    .accessibilityIdentifier("pack-link")
                if link.isEmpty {
                    // iOS's own button: with it the app may read what was copied, without asking.
                    PasteButton(payloadType: String.self) { found in
                        Task { @MainActor in
                            link = found.first?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                            look()
                        }
                    }
                    .labelStyle(.titleOnly)
                    .buttonBorderShape(.capsule)
                    .controlSize(.large)
                } else {
                    Button("Look", action: look).buttonStyle(.bordered).disabled(isLooking)
                }
            }
            if isLooking || !problem.isEmpty {
                Text(isLooking ? "Looking..." : problem).foregroundStyle(isLooking ? Color.dim : Color.bright).accessibilityIdentifier("pack-problem")
            }
            Points([
                "The link can be one pack or a whole collection.",
                "The Hatch loads the stories by itself whenever no sound plays. You can put the phone away.",
                "Only add packs you have the right to use. Unhatched does not check or host them.",
            ])
            .padding(.vertical, 4)
        } header: {
            Text("Use a link").textCase(nil)
        }
        .asRows()
    }

    private func look() {
        let text = link
        guard !isLooking, !text.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        isLooking = true
        Task {
            defer { isLooking = false }
            do {
                let found = try await packs.open(text)
                problem = ""
                link = ""
                device.say(found.packs.count == 1 ? "Found \(found.packs[0].name)." : "Found \(found.packs.count) sound packs.")
            } catch {
                problem = PackWords.words(error as? PackLink.Problem ?? .noAnswer)
                device.speak(problem)
            }
        }
    }
}

private extension String {
    var nonEmpty: String? { isEmpty ? nil : self }
}
