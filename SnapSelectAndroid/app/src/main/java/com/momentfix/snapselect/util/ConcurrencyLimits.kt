package com.momentfix.snapselect.util

object ConcurrencyLimits {
    /** Files per progressive enumeration batch (~3000 CR3 workload). */
    const val ENUMERATION_BATCH_SIZE = 64

    /** Concurrent CR3/JPEG preview decodes — keep low for USB I/O. */
    const val PREVIEW_DECODE = 3

    /** Soft memory thumbnail cap. */
    const val MEMORY_THUMBNAIL_SOFT_CAP = 180
}
