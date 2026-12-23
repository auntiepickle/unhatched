import SwiftUI
import UIKit

@main
struct UnhatchedApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(AppModel.shared)
                .preferredColorScheme(.dark)
                .fontDesign(.rounded)
                .tint(.coral)
        }
    }
}

/// Only here for the row under the app's icon, "App settings". It comes in with the scene when the app starts with it,
/// and through the scene's delegate when the app is running already.
final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, configurationForConnecting connectingSceneSession: UISceneSession,
                     options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        if let item = options.shortcutItem { _ = Self.open(item) }
        let configuration = UISceneConfiguration(name: nil, sessionRole: connectingSceneSession.role)
        configuration.delegateClass = SceneDelegate.self
        return configuration
    }

    static func open(_ item: UIApplicationShortcutItem) -> Bool {
        guard item.type == "app-settings" else { return false }
        AppModel.shared.sheet = .settings
        return true
    }
}

final class SceneDelegate: NSObject, UIWindowSceneDelegate {
    func windowScene(_ windowScene: UIWindowScene, performActionFor shortcutItem: UIApplicationShortcutItem,
                     completionHandler: @escaping (Bool) -> Void) {
        completionHandler(AppDelegate.open(shortcutItem))
    }
}
