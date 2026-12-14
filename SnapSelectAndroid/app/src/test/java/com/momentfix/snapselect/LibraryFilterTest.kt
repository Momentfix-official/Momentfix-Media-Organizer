package com.momentfix.snapselect

import com.momentfix.snapselect.model.LibraryFilter
import com.momentfix.snapselect.model.LibrarySort
import com.momentfix.snapselect.model.MediaKind
import com.momentfix.snapselect.model.PhotoRecord
import com.momentfix.snapselect.model.SelectState
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LibraryFilterTest {
    @Test
    fun filterMatchesStates() {
        assertTrue(LibraryFilter.ALL.matches(SelectState.REJECT))
        assertTrue(LibraryFilter.PICK.matches(SelectState.PICK))
        assertFalse(LibraryFilter.PICK.matches(SelectState.UNSET))
        assertTrue(LibraryFilter.UNSET.matches(SelectState.UNSET))
    }

    @Test
    fun sortByName() {
        val a = photo("a.jpg", 1)
        val b = photo("b.jpg", 2)
        assertTrue(LibrarySort.NAME_AZ.compare(a, b) < 0)
        assertTrue(LibrarySort.NAME_ZA.compare(a, b) > 0)
        assertTrue(LibrarySort.DATE_NEWEST.compare(a, b) > 0)
    }

    private fun photo(name: String, modified: Long) = PhotoRecord(
        documentId = name,
        relativePath = name,
        fileName = name,
        fileSize = 1,
        lastModified = modified,
        kind = MediaKind.JPEG,
        documentUri = "content://test/$name",
    )
}
