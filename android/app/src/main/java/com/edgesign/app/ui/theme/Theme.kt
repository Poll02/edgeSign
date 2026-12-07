package com.edgesign.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val EdgeSignDarkColorScheme = darkColorScheme(
    primary = CyanAccent,
    onPrimary = Color(0xFF04131E),
    primaryContainer = Color(0xFF0E3A5C),
    onPrimaryContainer = TextPrimary,
    secondary = EmeraldVerified,
    onSecondary = Color(0xFF032116),
    secondaryContainer = EmeraldContainer,
    onSecondaryContainer = Color(0xFFA7F3D0),
    tertiary = AmberPqc,
    onTertiary = Color(0xFF241400),
    background = SlateBg,
    onBackground = TextPrimary,
    surface = SlateSurface,
    onSurface = TextPrimary,
    surfaceVariant = SlateSurfaceAlt,
    onSurfaceVariant = TextMuted,
    outline = SlateBorder,
    error = CoralVerify,
    onError = Color.White,
    errorContainer = ErrorContainer,
    onErrorContainer = ErrorText,
)

@Composable
fun EdgeSignTheme(
    content: @Composable () -> Unit
) {
    MaterialTheme(
        colorScheme = EdgeSignDarkColorScheme,
        typography = Typography,
        content = content
    )
}
