import Foundation
import ImageIO
import UIKit

/// ImageIO embedded-thumbnail loader for CR3/JPEG. Never blocks the main thread for decode.
/// Spike: `spike-cr3-preview`.
actor ThumbnailService {
    static let shared = ThumbnailService()

    private let memory = NSCache<NSString, UIImage>()
    private let diskRoot: URL
    private let decodeGate: AsyncSemaphore

    init(diskRoot: URL? = nil) {
        let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first!
        let root = diskRoot ?? caches.appendingPathComponent("SnapSelect/Thumbnails", isDirectory: true)
        try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        self.diskRoot = root
        self.decodeGate = AsyncSemaphore(value: ConcurrencyLimits.thumbnailDecode)
        memory.countLimit = ConcurrencyLimits.memoryThumbnailSoftCap
    }

    func thumbnail(
        for photo: PhotoRecord,
        sourceRoot: URL,
        maxPixelSize: CGFloat = 360
    ) async -> UIImage? {
        let cacheKey = cacheKeyString(photo: photo, maxPixelSize: maxPixelSize)
        if let hit = memory.object(forKey: cacheKey as NSString) {
            return hit
        }

        let diskURL = diskRoot.appendingPathComponent(cacheKey).appendingPathExtension("jpg")
        if let data = try? Data(contentsOf: diskURL), let image = UIImage(data: data) {
            memory.setObject(image, forKey: cacheKey as NSString)
            return image
        }

        await decodeGate.wait()
        defer { Task { await decodeGate.signal() } }

        let fileURL = photo.resolvedURL(relativeTo: sourceRoot)
        guard let image = Self.decodeEmbeddedThumbnail(url: fileURL, maxPixelSize: maxPixelSize) else {
            return nil
        }

        memory.setObject(image, forKey: cacheKey as NSString)
        if let jpeg = image.jpegData(compressionQuality: 0.82) {
            try? jpeg.write(to: diskURL, options: [.atomic])
        }
        return image
    }

    /// Drop cached entries so a failed/partial decode can be retried.
    func invalidate(photo: PhotoRecord) {
        let sizes: [CGFloat] = [160, 360, 1200, 1600]
        for size in sizes {
            let key = cacheKeyString(photo: photo, maxPixelSize: size)
            memory.removeObject(forKey: key as NSString)
            let diskURL = diskRoot.appendingPathComponent(key).appendingPathExtension("jpg")
            try? FileManager.default.removeItem(at: diskURL)
        }
    }

    /// ImageIO path: prefer embedded preview; create thumbnail if absent; apply transform.
    nonisolated static func decodeEmbeddedThumbnail(url: URL, maxPixelSize: CGFloat) -> UIImage? {
        guard MediaKind.isAllowed(url: url) else { return nil }
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }

        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageIfAbsent: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: Int(maxPixelSize),
            kCGImageSourceShouldCacheImmediately: true
        ]

        guard let cgImage = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else {
            return nil
        }
        return UIImage(cgImage: cgImage)
    }

    private func cacheKeyString(photo: PhotoRecord, maxPixelSize: CGFloat) -> String {
        let mtime = Int((photo.contentModificationDate ?? .distantPast).timeIntervalSince1970)
        let safePath = photo.relativePath
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: ":", with: "_")
        return "\(safePath)_\(photo.fileSize)_\(mtime)_\(Int(maxPixelSize))"
    }
}

/// Lightweight async semaphore for decode concurrency caps.
actor AsyncSemaphore {
    private var value: Int
    private var waiters: [CheckedContinuation<Void, Never>] = []

    init(value: Int) {
        self.value = value
    }

    func wait() async {
        if value > 0 {
            value -= 1
            return
        }
        await withCheckedContinuation { cont in
            waiters.append(cont)
        }
    }

    func signal() {
        if let first = waiters.first {
            waiters.removeFirst()
            first.resume()
        } else {
            value += 1
        }
    }
}
