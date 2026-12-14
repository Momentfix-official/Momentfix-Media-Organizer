package com.momentfix.snapselect.preview

import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

/**
 * Lightweight CR3 (ISO BMFF / `crx`) embedded JPEG extractor.
 * Spike: spike-cr3-preview — scan for JPEG SOI…EOI inside the container without full RAW demosaic.
 *
 * Strategy:
 * 1. Prefer scanning known preview-bearing regions via sequential box walk when practical.
 * 2. Fall back to a bounded binary scan for FF D8 … FF D9 (largest JPEG wins for loupe).
 *
 * Pure Kotlin — no NDK. Unit-testable with synthetic fixtures.
 */
object Cr3PreviewExtractor {

    private const val JPEG_SOI_0: Int = 0xFF
    private const val JPEG_SOI_1: Int = 0xD8
    private const val JPEG_EOI_0: Int = 0xFF
    private const val JPEG_EOI_1: Int = 0xD9

    /** Default scan budget — enough for typical Canon preview placement near file head/mid. */
    const val DEFAULT_MAX_SCAN_BYTES: Int = 8 * 1024 * 1024

    data class Result(
        val jpegBytes: ByteArray,
        val offset: Int,
        val method: String,
    ) {
        override fun equals(other: Any?): Boolean {
            if (this === other) return true
            if (other !is Result) return false
            return offset == other.offset &&
                method == other.method &&
                jpegBytes.contentEquals(other.jpegBytes)
        }

        override fun hashCode(): Int =
            31 * (31 * jpegBytes.contentHashCode() + offset) + method.hashCode()
    }

    /**
     * Extract the largest embedded JPEG found within [maxScanBytes] of [input].
     * Returns null if no valid JPEG markers are found.
     */
    fun extractLargestJpeg(
        input: InputStream,
        maxScanBytes: Int = DEFAULT_MAX_SCAN_BYTES,
    ): Result? {
        val buffer = readUpTo(input, maxScanBytes)
        if (buffer.isEmpty()) return null

        // Try BMFF walk first (cheap when preview sits in early boxes).
        walkBmffForJpeg(buffer)?.let { return it }

        return scanLargestJpeg(buffer, method = "marker-scan")
    }

    /** minSdk-safe bounded read (avoid InputStream.readNBytes — API 33+). */
    fun readUpTo(input: InputStream, maxBytes: Int): ByteArray {
        val chunks = ArrayList<ByteArray>()
        var remaining = maxBytes
        val tmp = ByteArray(64 * 1024)
        var total = 0
        while (remaining > 0) {
            val n = input.read(tmp, 0, minOf(tmp.size, remaining))
            if (n <= 0) break
            chunks.add(tmp.copyOf(n))
            remaining -= n
            total += n
        }
        if (chunks.isEmpty()) return ByteArray(0)
        if (chunks.size == 1) return chunks[0]
        val out = ByteArray(total)
        var pos = 0
        for (c in chunks) {
            System.arraycopy(c, 0, out, pos, c.size)
            pos += c.size
        }
        return out
    }

    /**
     * Walk top-level ISO BMFF boxes and scan each payload for JPEG.
     * Tolerates incomplete / non-canonical CR3 by falling through to full scan.
     */
    fun walkBmffForJpeg(data: ByteArray): Result? {
        if (data.size < 8) return null
        var offset = 0
        var best: Result? = null
        var boxes = 0
        while (offset + 8 <= data.size && boxes < 64) {
            val sizeField = readUInt32(data, offset)
            val type = String(data, offset + 4, 4, Charsets.US_ASCII)
            val headerSize: Int
            val boxSize: Long
            when {
                sizeField == 1L && offset + 16 <= data.size -> {
                    boxSize = readUInt64(data, offset + 8)
                    headerSize = 16
                }
                sizeField == 0L -> {
                    boxSize = (data.size - offset).toLong()
                    headerSize = 8
                }
                else -> {
                    boxSize = sizeField
                    headerSize = 8
                }
            }
            if (boxSize < headerSize || offset + boxSize > data.size) break
            val payloadStart = offset + headerSize
            val payloadEnd = (offset + boxSize).toInt()
            // Preview JPEGs commonly live in uuid / free / mdat-adjacent early boxes.
            if (type != "ftyp" && type != "moov") {
                scanLargestJpeg(
                    data,
                    from = payloadStart,
                    to = payloadEnd,
                    method = "bmff:$type",
                )?.let { candidate ->
                    if (best == null || candidate.jpegBytes.size > best!!.jpegBytes.size) {
                        best = candidate
                    }
                }
            }
            offset += boxSize.toInt()
            boxes++
        }
        return best
    }

    fun scanLargestJpeg(
        data: ByteArray,
        from: Int = 0,
        to: Int = data.size,
        method: String = "marker-scan",
    ): Result? {
        val end = minOf(to, data.size)
        var i = maxOf(0, from)
        var bestStart = -1
        var bestEnd = -1

        while (i + 1 < end) {
            if (data[i].toInt() and 0xFF == JPEG_SOI_0 &&
                data[i + 1].toInt() and 0xFF == JPEG_SOI_1
            ) {
                val eoi = findEoi(data, i + 2, end)
                if (eoi > 0) {
                    val length = eoi + 2 - i
                    if (length > (bestEnd - bestStart)) {
                        bestStart = i
                        bestEnd = eoi + 2
                    }
                    i = eoi + 2
                    continue
                }
            }
            i++
        }

        if (bestStart < 0) return null
        return Result(
            jpegBytes = data.copyOfRange(bestStart, bestEnd),
            offset = bestStart,
            method = method,
        )
    }

    private fun findEoi(data: ByteArray, from: Int, end: Int): Int {
        var i = from
        while (i + 1 < end) {
            if (data[i].toInt() and 0xFF == JPEG_EOI_0 &&
                data[i + 1].toInt() and 0xFF == JPEG_EOI_1
            ) {
                return i
            }
            i++
        }
        return -1
    }

    private fun readUInt32(data: ByteArray, offset: Int): Long {
        return ByteBuffer.wrap(data, offset, 4).order(ByteOrder.BIG_ENDIAN).int.toLong() and 0xFFFFFFFFL
    }

    private fun readUInt64(data: ByteArray, offset: Int): Long {
        return ByteBuffer.wrap(data, offset, 8).order(ByteOrder.BIG_ENDIAN).long
    }
}
