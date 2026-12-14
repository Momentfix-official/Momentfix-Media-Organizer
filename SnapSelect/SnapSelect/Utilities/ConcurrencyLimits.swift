import Foundation

/// Caps for ~3000 CR3 progressive browse — never flood the SD / UI.
enum ConcurrencyLimits {
    /// Parallel ImageIO thumbnail decodes.
    static let thumbnailDecode = 4
    /// Parallel metadata resource-key reads during enumeration batches.
    static let metadataRead = 8
    /// How many files to yield per enumeration batch before yielding to UI.
    static let enumerationBatchSize = 64
    /// Max in-memory decoded thumbnails (approx).
    static let memoryThumbnailSoftCap = 256
}
