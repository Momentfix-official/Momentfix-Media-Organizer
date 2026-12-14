package com.momentfix.snapselect.ui

sealed class NavDestination {
    data object Grid : NavDestination()
    data class Viewer(val index: Int) : NavDestination()
    data class Compare(val leftId: String, val rightId: String) : NavDestination()
    data class LrHandoff(val copiedCount: Int) : NavDestination()
}
