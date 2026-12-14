package com.momentfix.snapselect

import com.momentfix.snapselect.model.MediaKind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MediaKindTest {
    @Test
    fun whitelist_acceptsCr3AndJpeg() {
        assertEquals(MediaKind.CR3, MediaKind.fromFileName("IMG_0001.CR3"))
        assertEquals(MediaKind.JPEG, MediaKind.fromFileName("IMG_0001.JPG"))
        assertEquals(MediaKind.JPEG, MediaKind.fromFileName("shot.jpeg"))
        assertEquals(MediaKind.JPEG, MediaKind.fromFileName("shot.JPE"))
    }

    @Test
    fun whitelist_rejectsMp4AndOther() {
        assertNull(MediaKind.fromFileName("MVI_0001.MP4"))
        assertNull(MediaKind.fromFileName("clip.mov"))
        assertNull(MediaKind.fromFileName("notes.txt"))
        assertTrue(MediaKind.allowedExtensions.contains("cr3"))
        assertTrue(!MediaKind.allowedExtensions.contains("mp4"))
    }
}
