import Foundation

/// Persists security-scoped bookmarks under Application Support.
/// Spike: `spike-sd-bookmark` / `spike-export-bookmark`.
actor BookmarkStore {
    enum Key: String {
        case sourceFolder = "sourceFolderBookmark"
        case exportFolder = "exportFolderBookmark"
        case lastSessionJSON = "lastSession.json"
    }

    private let directory: URL

    init(directory: URL? = nil) {
        if let directory {
            self.directory = directory
        } else {
            let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
            let dir = base.appendingPathComponent("SnapSelect", isDirectory: true)
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            self.directory = dir
        }
    }

    func saveBookmark(_ data: Data, for key: Key) throws {
        let url = directory.appendingPathComponent(key.rawValue)
        try data.write(to: url, options: [.atomic])
    }

    func loadBookmark(for key: Key) -> Data? {
        let url = directory.appendingPathComponent(key.rawValue)
        return try? Data(contentsOf: url)
    }

    func clearBookmark(for key: Key) {
        let url = directory.appendingPathComponent(key.rawValue)
        try? FileManager.default.removeItem(at: url)
    }

    func saveSession(_ session: Session) throws {
        let url = directory.appendingPathComponent(Key.lastSessionJSON.rawValue)
        let data = try JSONEncoder().encode(session)
        try data.write(to: url, options: [.atomic])
    }

    func loadSession() -> Session? {
        let url = directory.appendingPathComponent(Key.lastSessionJSON.rawValue)
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(Session.self, from: data)
    }
}
