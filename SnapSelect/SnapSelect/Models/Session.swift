import Foundation

struct Session: Identifiable, Codable, Hashable, Sendable {
    var id: UUID
    var displayName: String
    var createdAt: Date
    /// Security-scoped bookmark for the SD / source folder.
    var sourceFolderBookmark: Data
    /// Last Export destination bookmark (optional until first export).
    var exportFolderBookmark: Data?
    var photos: [PhotoRecord]

    init(
        id: UUID = UUID(),
        displayName: String,
        createdAt: Date = Date(),
        sourceFolderBookmark: Data,
        exportFolderBookmark: Data? = nil,
        photos: [PhotoRecord] = []
    ) {
        self.id = id
        self.displayName = displayName
        self.createdAt = createdAt
        self.sourceFolderBookmark = sourceFolderBookmark
        self.exportFolderBookmark = exportFolderBookmark
        self.photos = photos
    }

    var pickCount: Int { photos.filter { $0.state == .pick }.count }
    var rejectCount: Int { photos.filter { $0.state == .reject }.count }
    var unsetCount: Int { photos.filter { $0.state == .unset }.count }
}
