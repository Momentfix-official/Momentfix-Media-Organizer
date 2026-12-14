package com.momentfix.snapselect.model

/**
 * MVP whitelist: CR3 and JPEG only. MP4 and other media are ignored.
 */
enum class MediaKind(val extensions: Set<String>) {
    CR3(setOf("cr3")),
    JPEG(setOf("jpg", "jpeg", "jpe"));

    companion object {
        val allowedExtensions: Set<String> =
            entries.flatMap { it.extensions }.toSet()

        fun fromFileName(fileName: String): MediaKind? {
            val ext = fileName.substringAfterLast('.', missingDelimiterValue = "")
                .lowercase()
            return when (ext) {
                "cr3" -> CR3
                "jpg", "jpeg", "jpe" -> JPEG
                else -> null
            }
        }

        fun isAllowed(fileName: String): Boolean = fromFileName(fileName) != null
    }
}
