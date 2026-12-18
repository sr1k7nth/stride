package dev.sr1k7nth.stride.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val StrideBg = Color(0xFF141415)
val StrideRaised = Color(0xFF1C1C24)
val StrideRaisedHi = Color(0xFF22222C)
val StrideLine = Color(0xFF252530)
val StrideText = Color(0xFFCDCDCD)
val StrideDim = Color(0xFF878787)
val StrideFaint = Color(0xFF606079)
val StrideAccent = Color(0xFFB4D4CF)
val StrideHeat = Color(0xFF9ED474)
val StrideLate = Color(0xFFD8647E)

private val StrideColors = darkColorScheme(
    primary = StrideAccent,
    onPrimary = StrideBg,
    primaryContainer = StrideRaisedHi,
    onPrimaryContainer = StrideText,
    secondary = StrideHeat,
    onSecondary = StrideBg,
    tertiary = StrideLate,
    background = StrideBg,
    onBackground = StrideText,
    surface = StrideRaised,
    onSurface = StrideText,
    surfaceVariant = StrideRaisedHi,
    onSurfaceVariant = StrideDim,
    outline = StrideLine,
    error = StrideLate,
    onError = StrideBg,
)

@Composable
fun StrideTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = StrideColors, content = content)
}
