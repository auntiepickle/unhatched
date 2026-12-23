# The app over the air, with TestFlight

For whoever publishes the app. It needs a paid Apple Developer membership. No Mac: GitHub builds, signs and uploads
(`.github/workflows/ios-testflight.yml`). Nobody but the account owner handles the key and the sign-in.
**Not run yet**: this is written from Apple's documentation.

## Once, by the account owner

1. **Membership active, agreements signed**: [App Store Connect](https://appstoreconnect.apple.com) shows a banner while one waits.
2. **The app's identifier**: developer.apple.com, Certificates, Identifiers & Profiles, Identifiers, plus: App IDs, App, bundle ID
   (explicit) `io.github.auntiepickle.unhatched`, no extra capabilities.
3. **The app's entry**: App Store Connect, Apps, plus, New App: iOS, a name nobody else has, English, that bundle ID, SKU `unhatched`.
4. **A key for GitHub**: App Store Connect, Users and Access, Integrations, Team Keys, Generate. Access: Admin, because signing with
   Apple's cloud certificate needs it. Download the file (keep it; it can be fetched only once) and note the Key ID and Issuer ID.
   This key can change the whole developer account: it belongs in a password manager and in GitHub's secrets, nowhere else.
5. **GitHub**, repository Settings, Environments, New: `testflight`. Required reviewers: yourself. Deployment branches: `ios/testflight`.
   Then four secrets in that environment: `ASC_KEY` (the whole text of the .p8 file), `ASC_KEY_ID`, `ASC_ISSUER_ID`, `APPLE_TEAM_ID`.
6. **The first tester**: App Store Connect, the app, TestFlight, Internal Testing, plus: a group with yourself in it, automatic
   distribution on. Then TestFlight from the App Store on the iPhone, with the same Apple ID.

## For each version

Push to `ios/testflight`. GitHub builds the app without a signature (unless it has built the same one in the last three days) and
rehearses the upload without the key. Then it asks for your approval; after that it signs and uploads, and App Store Connect
processes the build. Macs are scarce at times: a job that found none is asked for again with "Re-run failed jobs". Only the last one
needs your approval, and needs it each time. A build works for 90 days.
Internal testers have to be users of the App Store Connect account (up to 100). Testers from outside need a build without
`testFlightInternalTestingOnly` and Apple's review of the first one.

## What the app says about itself

- **Encryption** (`ITSAppUsesNonExemptEncryption` = no): only what iOS brings along. The account owner answers for this.
- **Privacy** (`PrivacyInfo.xcprivacy`): collects nothing, tracks nobody; UserDefaults for its own settings.
