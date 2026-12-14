import Foundation

enum SelectState: String, Codable, Hashable, Sendable {
    case unset
    case pick
    case reject
}

struct PhotoRecord: Identifiable, Hashable, Codable, Sendable {
    var id: String { relativePath }

    /// Path relative to the session source folder.
    var relativePath: String
    var fileName: String
    var fileSize: Int64
    var contentModificationDate: Date?
    var kind: MediaKind
    var state: SelectState
    var updatedAt: Date

    init(
        relativePath: String,
        fileName: String,
        fileSize: Int64,
        contentModificationDate: Date?,
        kind: MediaKind,
        state: SelectState = .unset,
        updatedAt: Date = Date()
    ) {
        self.relativePath = relativePath
        self.fileName = fileName
        self.fileSize = fileSize
        self.contentModificationDate = contentModificationDate
        self.kind = kind
        self.state = state
        self.updatedAt = updatedAt
    }

    func resolvedURL(relativeTo folder: URL) -> URL {
        folder.appendingPathComponent(relativePath)
    }
}
