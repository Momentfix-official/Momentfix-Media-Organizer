import Foundation

enum FolderAccessError: LocalizedError, Equatable {
    case bookmarkCreateFailed
    case bookmarkResolveFailed
    case staleBookmark
    case accessDenied
    case volumeUnavailable
    case notADirectory

    var errorDescription: String? {
        switch self {
        case .bookmarkCreateFailed:
            return "Could not create a security-scoped bookmark for this folder."
        case .bookmarkResolveFailed:
            return "Could not restore the saved folder. Please choose it again."
        case .staleBookmark:
            return "The saved folder bookmark is stale (card remounted or permission revoked). Choose the folder again."
        case .accessDenied:
            return "Access denied. Re-select the folder, or check Settings → Privacy → Files and Folders."
        case .volumeUnavailable:
            return "SD card or volume is unavailable. Reconnect the card, then re-open the folder."
        case .notADirectory:
            return "Selected item is not a folder."
        }
    }
}

/// Resolved security-scoped folder. Call `stopAccessing` when done with a work unit.
struct ScopedFolder: @unchecked Sendable {
    let url: URL
    let bookmarkData: Data
    private let didStartAccess: Bool

    init(url: URL, bookmarkData: Data, didStartAccess: Bool) {
        self.url = url
        self.bookmarkData = bookmarkData
        self.didStartAccess = didStartAccess
    }

    func stopAccessing() {
        if didStartAccess {
            url.stopAccessingSecurityScopedResource()
        }
    }
}

/// Document Picker folder → bookmark persist/restore + graceful SD disconnect.
/// Spike: `spike-sd-bookmark`.
final class FolderAccessService: @unchecked Sendable {
    static let shared = FolderAccessService()

    /// Create a minimal bookmark from a user-picked folder URL (must already have been security-scoped by the picker).
    func makeBookmark(from folderURL: URL) throws -> Data {
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: folderURL.path, isDirectory: &isDir), isDir.boolValue else {
            throw FolderAccessError.notADirectory
        }

        let accessing = folderURL.startAccessingSecurityScopedResource()
        defer {
            if accessing { folderURL.stopAccessingSecurityScopedResource() }
        }

        do {
            // iOS/iPadOS: use .minimalBookmark (not macOS .withSecurityScope).
            return try folderURL.bookmarkData(
                options: [.minimalBookmark],
                includingResourceValuesForKeys: nil,
                relativeTo: nil
            )
        } catch {
            throw FolderAccessError.bookmarkCreateFailed
        }
    }

    /// Resolve bookmark and start security-scoped access.
    func resolve(bookmark data: Data) throws -> ScopedFolder {
        var isStale = false
        let url: URL
        do {
            url = try URL(
                resolvingBookmarkData: data,
                options: [],
                relativeTo: nil,
                bookmarkDataIsStale: &isStale
            )
        } catch {
            throw FolderAccessError.bookmarkResolveFailed
        }

        if isStale {
            // Still try to use the URL if access works; surface stale so UI can refresh bookmark.
            let accessing = url.startAccessingSecurityScopedResource()
            if !accessing || !FileManager.default.fileExists(atPath: url.path) {
                if accessing { url.stopAccessingSecurityScopedResource() }
                throw FolderAccessError.staleBookmark
            }
            // Re-create bookmark while we have access.
            let refreshed: Data
            do {
                refreshed = try url.bookmarkData(
                    options: [.minimalBookmark],
                    includingResourceValuesForKeys: nil,
                    relativeTo: nil
                )
            } catch {
                url.stopAccessingSecurityScopedResource()
                throw FolderAccessError.staleBookmark
            }
            return ScopedFolder(url: url, bookmarkData: refreshed, didStartAccess: true)
        }

        guard FileManager.default.fileExists(atPath: url.path) else {
            throw FolderAccessError.volumeUnavailable
        }

        let accessing = url.startAccessingSecurityScopedResource()
        // Some providers return false for children but true for the bookmarked folder root;
        // if the path exists and we are the bookmarked URL, still attempt I/O.
        if !accessing {
            // Probe readability; if it fails, treat as access denied / volume gone.
            do {
                _ = try FileManager.default.contentsOfDirectory(
                    at: url,
                    includingPropertiesForKeys: nil,
                    options: [.skipsHiddenFiles]
                )
            } catch {
                throw FolderAccessError.accessDenied
            }
        }

        return ScopedFolder(url: url, bookmarkData: data, didStartAccess: accessing)
    }

    /// Probe whether the scoped folder is still readable (SD still mounted).
    func isReachable(_ folder: ScopedFolder) -> Bool {
        var isDir: ObjCBool = false
        let exists = FileManager.default.fileExists(atPath: folder.url.path, isDirectory: &isDir)
        return exists && isDir.boolValue
    }
}
