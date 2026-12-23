import Foundation
import Security

/// The names and passwords, one for each Hatch. They stay on this device: not in backups for another one, not in iCloud.
/// Readable after the first unlock, so that Siri can turn the light off while the phone is locked.
enum Keychain {
    private static let service = "Unhatched login"

    static func login(for hatch: UUID) -> Login? {
        var query = item(hatch)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var found: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &found) == errSecSuccess, let data = found as? Data else { return nil }
        return try? JSONDecoder().decode(Login.self, from: data)
    }

    @discardableResult
    static func save(_ login: Login, for hatch: UUID) -> Bool {
        guard let data = try? JSONEncoder().encode(login) else { return false }
        remove(for: hatch)
        var new = item(hatch)
        new[kSecValueData as String] = data
        new[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        return SecItemAdd(new as CFDictionary, nil) == errSecSuccess
    }

    static func remove(for hatch: UUID) {
        SecItemDelete(item(hatch) as CFDictionary)
    }

    /// The Keychain outlives the app: what an earlier installation left goes when the app starts for the first time.
    static func removeAll() {
        SecItemDelete([kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service] as CFDictionary)
    }

    private static func item(_ hatch: UUID) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: hatch.uuidString]
    }
}
