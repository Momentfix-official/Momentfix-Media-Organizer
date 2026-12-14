import Foundation
import UniformTypeIdentifiers

/// MVP whitelist: CR3 and JPEG only. MP4 and other media are ignored.
enum MediaKind: String, Codable, Hashable, Sendable {
    case cr3
    case jpeg

    var fileExtension: String {
        switch self {
        case .cr3: return "cr3"
        case .jpeg: return "jpg"
        }
    }

    static let allowedExtensions: Set<String> = [
        "cr3",
        "jpg", "jpeg", "jpe"
    ]

    static func from(url: URL) -> MediaKind? {
        let ext = url.pathExtension.lowercased()
        switch ext {
        case "cr3":
            return .cr3
        case "jpg", "jpeg", "jpe":
            return .jpeg
        default:
            return nil
        }
    }

    static func isAllowed(url: URL) -> Bool {
        from(url: url) != nil
    }
}

extension UTType {
    /// Prefer system RAW if available; fall back to data for Document Picker filters.
    static var canonCR3: UTType {
        UTType(filenameExtension: "cr3") ?? .data
    }
}
