package com.momentfix.snapselect

import com.momentfix.snapselect.preview.Cr3PreviewExtractor
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream

class Cr3PreviewExtractorTest {
    @Test
    fun extractsEmbeddedJpegFromSyntheticCr3() {
        val bytes = javaClass.classLoader!!
            .getResourceAsStream("sample_with_preview.cr3")!!
            .readBytes()
        val result = Cr3PreviewExtractor.extractLargestJpeg(ByteArrayInputStream(bytes))
        assertNotNull(result)
        val jpeg = result!!.jpegBytes
        assertTrue(jpeg.size > 20)
        assertEquals(0xFF.toByte(), jpeg[0])
        assertEquals(0xD8.toByte(), jpeg[1])
        assertEquals(0xFF.toByte(), jpeg[jpeg.lastIndex - 1])
        assertEquals(0xD9.toByte(), jpeg[jpeg.lastIndex])
    }

    @Test
    fun markerScanFindsLargestJpeg() {
        val small = byteArrayOf(
            0xFF.toByte(), 0xD8.toByte(), 0x01, 0xFF.toByte(), 0xD9.toByte()
        )
        val large = byteArrayOf(
            0xFF.toByte(), 0xD8.toByte(), 0x01, 0x02, 0x03, 0x04, 0xFF.toByte(), 0xD9.toByte()
        )
        val blob = byteArrayOf(0x00, 0x01) + small + byteArrayOf(0xAA.toByte()) + large
        val result = Cr3PreviewExtractor.scanLargestJpeg(blob)
        assertNotNull(result)
        assertEquals(large.size, result!!.jpegBytes.size)
    }

    @Test
    fun returnsNullWhenNoJpeg() {
        val blob = byteArrayOf(0, 1, 2, 3, 4, 5)
        assertEquals(null, Cr3PreviewExtractor.extractLargestJpeg(ByteArrayInputStream(blob)))
    }
}
