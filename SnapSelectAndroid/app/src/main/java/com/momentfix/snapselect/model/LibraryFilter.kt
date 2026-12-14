package com.momentfix.snapselect.model

enum class LibraryFilter {
    ALL,
    UNSET,
    PICK,
    REJECT;

    val title: String
        get() = when (this) {
            ALL -> "All"
            UNSET -> "Unset"
            PICK -> "PICK"
            REJECT -> "REJECT"
        }

    fun matches(state: SelectState): Boolean = when (this) {
        ALL -> true
        UNSET -> state == SelectState.UNSET
        PICK -> state == SelectState.PICK
        REJECT -> state == SelectState.REJECT
    }
}

enum class LibrarySort {
    DATE_NEWEST,
    DATE_OLDEST,
    NAME_AZ,
    NAME_ZA;

    val title: String
        get() = when (this) {
            DATE_NEWEST -> "Date ↓"
            DATE_OLDEST -> "Date ↑"
            NAME_AZ -> "Name A–Z"
            NAME_ZA -> "Name Z–A"
        }

    fun compare(a: PhotoRecord, b: PhotoRecord): Int = when (this) {
        DATE_NEWEST -> {
            val byTime = b.lastModified.compareTo(a.lastModified)
            if (byTime != 0) byTime else a.fileName.compareTo(b.fileName, ignoreCase = true)
        }
        DATE_OLDEST -> {
            val byTime = a.lastModified.compareTo(b.lastModified)
            if (byTime != 0) byTime else a.fileName.compareTo(b.fileName, ignoreCase = true)
        }
        NAME_AZ -> a.fileName.compareTo(b.fileName, ignoreCase = true)
        NAME_ZA -> b.fileName.compareTo(a.fileName, ignoreCase = true)
    }
}
