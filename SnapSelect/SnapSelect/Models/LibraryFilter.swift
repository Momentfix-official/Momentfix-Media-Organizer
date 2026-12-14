import Foundation

enum LibraryFilter: String, CaseIterable, Identifiable, Sendable {
    case all
    case unset
    case pick
    case reject

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .unset: return "Unset"
        case .pick: return "PICK"
        case .reject: return "REJECT"
        }
    }

    func matches(_ state: SelectState) -> Bool {
        switch self {
        case .all: return true
        case .unset: return state == .unset
        case .pick: return state == .pick
        case .reject: return state == .reject
        }
    }
}

enum LibrarySort: String, CaseIterable, Identifiable, Sendable {
    case dateNewest
    case dateOldest
    case nameAZ
    case nameZA

    var id: String { rawValue }

    var title: String {
        switch self {
        case .dateNewest: return "Date ↓"
        case .dateOldest: return "Date ↑"
        case .nameAZ: return "Name A–Z"
        case .nameZA: return "Name Z–A"
        }
    }

    func areInOrder(_ a: PhotoRecord, _ b: PhotoRecord) -> Bool {
        switch self {
        case .dateNewest:
            let da = a.contentModificationDate ?? .distantPast
            let db = b.contentModificationDate ?? .distantPast
            if da != db { return da > db }
            return a.fileName.localizedStandardCompare(b.fileName) == .orderedAscending
        case .dateOldest:
            let da = a.contentModificationDate ?? .distantFuture
            let db = b.contentModificationDate ?? .distantFuture
            if da != db { return da < db }
            return a.fileName.localizedStandardCompare(b.fileName) == .orderedAscending
        case .nameAZ:
            return a.fileName.localizedStandardCompare(b.fileName) == .orderedAscending
        case .nameZA:
            return a.fileName.localizedStandardCompare(b.fileName) == .orderedDescending
        }
    }
}
