import SwiftUI

/// What kind of sound a name speaks of. The app knows no sound in advance: the names come from the files on the card, and the
/// everyday words in them say which picture fits. The first rule with a word of the name wins, so "Rain on the car" is rain.
enum SoundKind: String, CaseIterable, Sendable {
    case water, ocean, beach, river, waterfall, mountain, forest, rain, thunder, wind, snow, night, owl, birds, fire, heart, noise, fan
    case laundry, hairdryer, vacuum, plane, train, road, crowd, spray, bowl, chimes, bell, clock, breathing, meditation, space, lullaby
    /// No word that is known here: an old wireless.
    case other

    /// Stories have it, too.
    static let story = SoundKind.other

    private static let rules: [(SoundKind, [String])] = [
        (.clock, ["clock", "alarm", "ticking"]),
        (.breathing, ["breathe", "breathing", "breath"]),
        (.hairdryer, ["hair dryer", "hairdryer", "blow dryer"]),
        (.vacuum, ["vacuum", "hoover"]),
        (.laundry, ["washer", "washing", "dryer", "dishwasher", "laundry"]),
        (.fan, ["fan", "fans", "air conditioner"]),
        (.chimes, ["chime", "chimes"]),
        (.bowl, ["bowl", "bowls", "gong"]),
        (.bell, ["bell", "bells"]),
        (.heart, ["heart", "heartbeat", "womb"]),
        (.fire, ["fire", "campfire", "fireplace", "bonfire", "embers"]),
        (.spray, ["shower", "sprinkler", "faucet", "bath"]),
        (.snow, ["snow", "snowstorm", "snowfall", "blizzard", "winter", "arctic", "ice"]),
        (.rain, ["rain", "rainstorm", "raindrops", "drizzle", "downpour"]),
        (.wind, ["sandstorm", "sand storm"]),
        (.thunder, ["thunder", "thunderstorm", "lightning", "storm"]),
        (.waterfall, ["waterfall", "waterfalls"]),
        (.beach, ["beach", "shore", "distance waves"]),
        (.ocean, ["ocean", "sea", "seawaves", "waves", "wave", "surf", "tide"]),
        (.river, ["river", "creek", "stream", "brook"]),
        (.owl, ["owl", "owls"]),
        (.birds, ["bird", "birds", "birdsong", "sparrow", "sparrows", "robin", "seagull", "seagulls"]),
        (.night, ["cricket", "crickets", "night", "frog", "frogs", "swamp", "cicadas"]),
        (.wind, ["wind", "winds", "breeze"]),
        (.mountain, ["mountain", "mountains", "alps"]),
        (.water, ["lake", "pond"]),
        (.forest, ["forest", "woods", "woodland", "jungle"]),
        (.water, ["water", "drops"]),
        (.plane, ["airplane", "plane", "jet", "cabin"]),
        (.train, ["train", "railway"]),
        (.road, ["highway", "car", "road", "traffic", "drive"]),
        (.crowd, ["crowd", "cafe", "coffee", "restaurant", "people"]),
        (.space, ["space", "cosmic", "planet", "galaxy"]),
        (.meditation, ["meditation", "meditative", "atmosphere", "ambient", "yoga"]),
        (.lullaby, ["lullaby", "lullabies", "twinkle", "brahms", "rock a bye", "music box"]),
        (.noise, ["noise", "static", "hum"]),
    ]

    /// The rules by their words, for a quick answer: a list asks for each of its hundred and more sounds whenever it is drawn.
    private static let ruleOfWord: [String: Int] = {
        var known: [String: Int] = [:]
        for (at, rule) in rules.enumerated() { for word in rule.1 where known[word] == nil && !word.contains(" ") { known[word] = at } }
        return known
    }()
    private static let phrases: [(text: String, rule: Int)] = rules.enumerated().flatMap { at, rule in
        rule.1.filter { $0.contains(" ") }.map { (text: " " + $0 + " ", rule: at) }
    }

    /// By whole words: a "train" is not in "training".
    init(of name: String) {
        let words = name.lowercased().split { !($0.isLetter || $0.isNumber) }.map { String($0) }
        var first = words.compactMap { Self.ruleOfWord[$0] }.min() ?? Int.max
        if words.count > 1 {
            let text = " " + words.joined(separator: " ") + " "
            for phrase in Self.phrases where phrase.rule < first && text.contains(phrase.text) { first = phrase.rule }
        }
        self = first == Int.max ? .other : Self.rules[first].0
    }

    /// The sound with this name, or the first one like it: the Hatch's files may be called something else.
    static func nearest(to name: String, in sounds: [String]) -> String {
        if let same = sounds.first(where: { $0.caseInsensitiveCompare(name) == .orderedSame }) { return same }
        let kind = SoundKind(of: name)
        return kind == .other ? name : sounds.first { SoundKind(of: $0) == kind } ?? name
    }

    /// The kind of all of these sounds; nil when they are of several.
    static func shared(by sounds: [String]) -> SoundKind? {
        guard let first = sounds.first.map({ SoundKind(of: $0) }), first != .other, sounds.count > 1 else { return nil }
        return sounds.allSatisfy { SoundKind(of: $0) == first } ? first : nil
    }

    func image(isSmall: Bool) -> Image { Image(decorative: "Sounds/\(rawValue)\(isSmall ? "-small" : "")") }
}

/// The picture of a sound.
struct SoundPicture: View {
    let kind: SoundKind
    let size: CGFloat

    init(kind: SoundKind, size: CGFloat) {
        self.kind = kind
        self.size = size
    }

    init(sound: String, size: CGFloat) { self.init(kind: SoundKind(of: sound), size: size) }

    var body: some View {
        kind.image(isSmall: size <= 44)
            .resizable()
            .scaledToFill()
            .frame(width: size, height: size)
            .asTile(size)
    }
}

extension View {
    /// A small picture beside words that say the same: its corners grow with it, and a fine line parts a dark one from the ground.
    func asTile(_ size: CGFloat) -> some View {
        let shape = RoundedRectangle(cornerRadius: min(14, size * 0.2), style: .continuous)
        return clipShape(shape).overlay { shape.strokeBorder(Color.white.opacity(0.08)) }.accessibilityHidden(true)
    }
}
