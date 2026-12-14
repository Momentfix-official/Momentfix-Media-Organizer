import Foundation

/// Proposes / creates the default Export destination per plan §8:
/// **On My iPad / SnapSelect / PICK** (app Documents equivalent when the user accepts default).
///
/// On iPadOS, apps cannot silently write into a user-visible "On My iPad/SnapSelect/PICK"
/// outside the sandbox without a Document Picker grant. Strategy:
/// 1. Ensure `Documents/SnapSelect/PICK` exists in the app container (Files → On My iPad → SnapSelect → PICK
///    when UIFileSharingEnabled / Documents browser is on).
/// 2. Offer that URL as the default Export target; user can change via Document Picker.
/// 3. Persist a bookmark once the user confirms (or after first successful use).
enum DefaultExportFolder {
    static let relativePathComponents = ["SnapSelect", "PICK"]

    /// Human-readable label for UI.
    static let displayPathHint = "On My iPad / SnapSelect / PICK"

    /// Creates Documents/SnapSelect/PICK if needed and returns its URL.
    @discardableResult
    static func ensureDefaultDirectory() throws -> URL {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first!
        var url = docs
        for component in relativePathComponents {
            url = url.appendingPathComponent(component, isDirectory: true)
        }
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    /// Bookmark for the default directory (no security scope needed for own Documents,
    /// but we still store bookmark Data for a uniform Export path).
    static func makeDefaultBookmark() throws -> Data {
        let url = try ensureDefaultDirectory()
        return try url.bookmarkData(
            options: [.minimalBookmark],
            includingResourceValuesForKeys: nil,
            relativeTo: nil
        )
    }
}
