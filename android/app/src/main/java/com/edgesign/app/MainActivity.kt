package com.edgesign.app

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleOwner
import com.edgesign.app.ui.theme.AmberPqc
import com.edgesign.app.ui.theme.BlueCv
import com.edgesign.app.ui.theme.CoralVerify
import com.edgesign.app.ui.theme.CyanAccent
import com.edgesign.app.ui.theme.EdgeSignTheme
import com.edgesign.app.ui.theme.EmeraldContainer
import com.edgesign.app.ui.theme.EmeraldVerified
import com.edgesign.app.ui.theme.ErrorContainer
import com.edgesign.app.ui.theme.ErrorText
import com.edgesign.app.ui.theme.SlateBg
import com.edgesign.app.ui.theme.SlateBorder
import com.edgesign.app.ui.theme.SlateSurface
import com.edgesign.app.ui.theme.SlateSurfaceAlt
import com.edgesign.app.ui.theme.TextMuted
import com.edgesign.app.ui.theme.TextPrimary
import com.edgesign.app.ui.theme.VioletNetwork
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.math.max

private const val DEFAULT_EDGE_URL = "http://127.0.0.1:5001/process"
private const val CLOUD_URL =
    "https://edgesign-cloud-256095182162.europe-west1.run.app/process-direct"
private const val PREFS_NAME = "edgesign_prefs"
private const val KEY_EDGE_URL = "edge_url"

// Shared OkHttp client instance reused across requests
private val httpClient: OkHttpClient = OkHttpClient.Builder()
    .connectTimeout(30, TimeUnit.SECONDS)
    .writeTimeout(30, TimeUnit.SECONDS)
    .readTimeout(60, TimeUnit.SECONDS)
    .build()

class MainActivity : ComponentActivity(), SensorEventListener {

    private lateinit var sensorManager: SensorManager
    private var rotationSensor: Sensor? = null

    private val pitchState = mutableFloatStateOf(0f)
    private val yawState = mutableFloatStateOf(0f)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // Initialize orientation sensor for device attitude metadata (pitch & yaw)
        sensorManager = getSystemService(Context.SENSOR_SERVICE) as SensorManager
        rotationSensor = sensorManager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)

        setContent {
            EdgeSignTheme {
                EdgeSignScreen(
                    pitch = pitchState.floatValue,
                    yaw = yawState.floatValue
                )
            }
        }
    }

    override fun onResume() {
        super.onResume()
        rotationSensor?.let {
            sensorManager.registerListener(this, it, SensorManager.SENSOR_DELAY_UI)
        }
    }

    override fun onPause() {
        super.onPause()
        sensorManager.unregisterListener(this)
    }

    override fun onSensorChanged(event: SensorEvent) {
        if (event.sensor.type == Sensor.TYPE_ROTATION_VECTOR) {
            val rotationMatrix = FloatArray(9)
            val orientation = FloatArray(3)
            SensorManager.getRotationMatrixFromVector(rotationMatrix, event.values)
            SensorManager.getOrientation(rotationMatrix, orientation)
            yawState.floatValue = Math.toDegrees(orientation[0].toDouble()).toFloat()
            pitchState.floatValue = Math.toDegrees(orientation[1].toDouble()).toFloat()
        }
    }

    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {
        // No-op
    }
}

data class LatencySegment(
    val label: String,
    val ms: Double,
    val color: Color
)

data class UploadResult(
    val status: String,
    val mode: String,
    val algorithm: String,
    val captureId: String,
    val edgeId: String,
    val sha256Prefix: String,
    val storagePath: String?,
    val clientE2eMs: Long,
    val origBytes: Long,
    val redactedBytes: Long,
    val bandwidthSavedPct: Double,
    val facesBlurred: Int,
    val signatureBytes: Int,
    val recordedPitch: Double?,
    val recordedYaw: Double?,
    val segments: List<LatencySegment>,
    val rawJsonPretty: String,
    val redactedBitmap: Bitmap?
)

@Composable
fun EdgeSignScreen(pitch: Float, yaw: Float) {
    val context = LocalContext.current
    val lifecycleOwner = remember(context) { context as LifecycleOwner }
    val prefs = remember { context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE) }
    val scope = rememberCoroutineScope()
    val scrollState = rememberScrollState()

    var edgeUrl by remember {
        mutableStateOf(prefs.getString(KEY_EDGE_URL, DEFAULT_EDGE_URL) ?: DEFAULT_EDGE_URL)
    }
    var showSettings by remember { mutableStateOf(false) }

    var mode by remember { mutableStateOf("EDGE") } // "EDGE" (3-Tier) or "CLOUD" (2-Tier)
    var algorithm by remember { mutableStateOf("ML-DSA-44") } // "ML-DSA-44" or "ECDSA"

    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.CAMERA
            ) == PackageManager.PERMISSION_GRANTED
        )
    }
    var lensFacing by remember { mutableIntStateOf(CameraSelector.LENS_FACING_BACK) }
    var imageCapture by remember { mutableStateOf<ImageCapture?>(null) }
    var cameraError by remember { mutableStateOf<String?>(null) }
    var isCapturing by remember { mutableStateOf(false) }

    var selectedBytes by remember { mutableStateOf<ByteArray?>(null) }
    var previewBitmap by remember { mutableStateOf<Bitmap?>(null) }
    var captureSource by remember { mutableStateOf("camera") } // "camera" or "gallery_test"
    var capturedPitch by remember { mutableFloatStateOf(pitch) }
    var capturedYaw by remember { mutableFloatStateOf(yaw) }
    var previewTab by remember { mutableIntStateOf(0) } // 0=After, 1=Before, 2=Compare

    var isLoading by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<UploadResult?>(null) }
    var showRawJson by remember { mutableStateOf(false) }

    val cameraPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { granted ->
        hasCameraPermission = granted
        if (!granted) {
            cameraError = "Camera permission denied. Grant permission or use Gallery (for testing)."
        } else {
            cameraError = null
        }
    }

    // Request camera permission automatically on first launch if not yet granted
    LaunchedEffect(Unit) {
        if (!hasCameraPermission) {
            cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    // Gallery picker kept strictly as a secondary convenience for emulator testing
    val galleryLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        uri?.let {
            scope.launch {
                val loaded = withContext(Dispatchers.IO) {
                    val bytes = context.contentResolver.openInputStream(it)?.use { stream ->
                        stream.readBytes()
                    }
                    val bmp = bytes?.let { raw -> decodeSampledBitmap(raw, maxDim = 1440) }
                    Pair(bytes, bmp)
                }
                if (loaded.first != null) {
                    selectedBytes = loaded.first
                    previewBitmap = loaded.second
                    captureSource = "gallery_test"
                    capturedPitch = pitch
                    capturedYaw = yaw
                    result = null
                    errorMsg = null
                    showRawJson = false
                }
            }
        }
    }

    fun captureFromLiveCamera() {
        val captureUseCase = imageCapture ?: return
        if (isCapturing) return

        // Freeze sensor attitude at the exact shutter moment
        val shutterPitch = pitch
        val shutterYaw = yaw
        isCapturing = true
        cameraError = null

        val capturesDir = File(context.cacheDir, "captures").apply { mkdirs() }
        val tempFile = File(capturesDir, "shutter_${System.currentTimeMillis()}.jpg")
        val outputOptions = ImageCapture.OutputFileOptions.Builder(tempFile).build()

        captureUseCase.takePicture(
            outputOptions,
            ContextCompat.getMainExecutor(context),
            object : ImageCapture.OnImageSavedCallback {
                override fun onImageSaved(outputFileResults: ImageCapture.OutputFileResults) {
                    scope.launch {
                        val loaded = withContext(Dispatchers.IO) {
                            val bytes = runCatching { tempFile.readBytes() }.getOrNull()
                            tempFile.delete()
                            val bmp = bytes?.let { raw -> decodeSampledBitmap(raw, maxDim = 1440) }
                            Pair(bytes, bmp)
                        }
                        if (loaded.first != null && loaded.second != null) {
                            selectedBytes = loaded.first
                            previewBitmap = loaded.second
                            captureSource = "camera"
                            capturedPitch = shutterPitch
                            capturedYaw = shutterYaw
                            result = null
                            errorMsg = null
                            showRawJson = false
                        } else {
                            cameraError = "Failed to decode captured photo."
                        }
                        isCapturing = false
                    }
                }

                override fun onError(exception: ImageCaptureException) {
                    tempFile.delete()
                    cameraError = exception.message ?: "Camera capture failed"
                    isCapturing = false
                }
            }
        )
    }

    Scaffold(containerColor = SlateBg) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(scrollState)
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            HeaderSection(
                pitch = pitch,
                yaw = yaw,
                showSettings = showSettings,
                onToggleSettings = { showSettings = !showSettings }
            )

            AnimatedVisibility(visible = showSettings) {
                EdgeEndpointSettingsCard(
                    edgeUrl = edgeUrl,
                    onEdgeUrlChange = { updated ->
                        edgeUrl = updated
                        prefs.edit().putString(KEY_EDGE_URL, updated.trim()).apply()
                    },
                    onReset = {
                        edgeUrl = DEFAULT_EDGE_URL
                        prefs.edit().putString(KEY_EDGE_URL, DEFAULT_EDGE_URL).apply()
                    }
                )
            }

            ConfigurationCard(
                mode = mode,
                onModeChange = { mode = it },
                algorithm = algorithm,
                onAlgorithmChange = { algorithm = it }
            )

            LiveCaptureCard(
                lifecycleOwner = lifecycleOwner,
                hasCameraPermission = hasCameraPermission,
                lensFacing = lensFacing,
                isCapturing = isCapturing,
                cameraError = cameraError,
                livePitch = pitch,
                liveYaw = yaw,
                capturedPitch = capturedPitch,
                capturedYaw = capturedYaw,
                captureSource = captureSource,
                selectedBytes = selectedBytes,
                previewBitmap = previewBitmap,
                result = result,
                previewTab = previewTab,
                onPreviewTabChange = { previewTab = it },
                onRequestCameraPermission = {
                    cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
                },
                onFlipCamera = {
                    lensFacing = if (lensFacing == CameraSelector.LENS_FACING_BACK) {
                        CameraSelector.LENS_FACING_FRONT
                    } else {
                        CameraSelector.LENS_FACING_BACK
                    }
                },
                onImageCaptureReady = { imageCapture = it },
                onCameraBindError = { cameraError = it },
                onShutterClick = { captureFromLiveCamera() },
                onRetake = {
                    selectedBytes = null
                    previewBitmap = null
                    result = null
                    errorMsg = null
                    showRawJson = false
                },
                onPickGalleryForTesting = { galleryLauncher.launch("image/*") }
            )

            Button(
                onClick = {
                    val bytes = selectedBytes ?: return@Button
                    val targetUrl = if (mode == "EDGE") edgeUrl.trim() else CLOUD_URL
                    val uid = if (mode == "EDGE") "android-3tier" else "android-2tier"
                    val uploadPitch = if (captureSource == "camera") capturedPitch else pitch
                    val uploadYaw = if (captureSource == "camera") capturedYaw else yaw

                    isLoading = true
                    errorMsg = null
                    result = null
                    showRawJson = false

                    scope.launch {
                        try {
                            val res = uploadImage(
                                url = targetUrl,
                                mode = mode,
                                imageBytes = bytes,
                                uid = uid,
                                algorithm = algorithm,
                                pitch = uploadPitch,
                                yaw = uploadYaw,
                                captureSource = captureSource
                            )
                            result = res
                            previewTab = if (res.redactedBitmap != null) 0 else 1
                        } catch (e: Exception) {
                            errorMsg = e.message ?: "Unknown network error"
                        } finally {
                            isLoading = false
                        }
                    }
                },
                enabled = selectedBytes != null && !isLoading,
                shape = RoundedCornerShape(14.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = CyanAccent,
                    contentColor = Color(0xFF04131E),
                    disabledContainerColor = SlateSurfaceAlt,
                    disabledContentColor = TextMuted
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp)
            ) {
                if (isLoading) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.5.dp,
                        color = Color(0xFF04131E)
                    )
                    Spacer(Modifier.width(10.dp))
                    Text(
                        text = if (mode == "EDGE") {
                            "Redacting & Signing on Edge..."
                        } else {
                            "Uploading Raw Image to Cloud..."
                        },
                        fontWeight = FontWeight.Bold
                    )
                } else {
                    Text(
                        text = if (mode == "EDGE") {
                            "Redact, Sign ($algorithm) & Upload"
                        } else {
                            "Upload Raw (2-Tier $algorithm)"
                        },
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp
                    )
                }
            }

            errorMsg?.let { err ->
                Card(
                    colors = CardDefaults.cardColors(containerColor = ErrorContainer),
                    border = BorderStroke(1.dp, CoralVerify.copy(alpha = 0.6f)),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp)
                    ) {
                        Text(
                            text = "REQUEST FAILED",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            color = CoralVerify
                        )
                        Text(
                            text = err,
                            color = ErrorText,
                            fontSize = 13.sp
                        )
                    }
                }
            }

            result?.let { res ->
                ResultsDashboard(
                    res = res,
                    showRawJson = showRawJson,
                    onToggleRawJson = { showRawJson = !showRawJson }
                )
            }
        }
    }
}

@Composable
private fun HeaderSection(
    pitch: Float,
    yaw: Float,
    showSettings: Boolean,
    onToggleSettings: () -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    text = "EdgeSign",
                    fontSize = 26.sp,
                    fontWeight = FontWeight.ExtraBold,
                    color = TextPrimary
                )
                StatusPill(
                    label = "PQC READY",
                    bg = CyanAccent.copy(alpha = 0.16f),
                    fg = CyanAccent
                )
            }
            Spacer(Modifier.height(2.dp))
            Text(
                text = String.format(
                    Locale.US,
                    "IMU Telemetry — Pitch %+.1f°  |  Yaw %+.1f°",
                    pitch,
                    yaw
                ),
                fontSize = 12.sp,
                color = TextMuted,
                fontFamily = FontFamily.Monospace
            )
        }
        Surface(
            onClick = onToggleSettings,
            shape = RoundedCornerShape(10.dp),
            color = if (showSettings) CyanAccent.copy(alpha = 0.18f) else SlateSurface,
            border = BorderStroke(1.dp, if (showSettings) CyanAccent else SlateBorder)
        ) {
            Text(
                text = if (showSettings) "Close" else "Edge IP",
                color = if (showSettings) CyanAccent else TextPrimary,
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)
            )
        }
    }
}

@Composable
private fun EdgeEndpointSettingsCard(
    edgeUrl: String,
    onEdgeUrlChange: (String) -> Unit,
    onReset: () -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = SlateSurface),
        border = BorderStroke(1.dp, SlateBorder),
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "Edge Node Endpoint",
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 13.sp,
                    color = TextPrimary
                )
                TextButton(onClick = onReset) {
                    Text("Reset localhost", fontSize = 12.sp, color = CyanAccent)
                }
            }
            OutlinedTextField(
                value = edgeUrl,
                onValueChange = onEdgeUrlChange,
                singleLine = true,
                textStyle = MaterialTheme.typography.bodySmall.copy(
                    fontFamily = FontFamily.Monospace,
                    color = TextPrimary
                ),
                modifier = Modifier.fillMaxWidth()
            )
            Text(
                text = "Use 127.0.0.1:5001 with adb reverse, or http://<MAC_LAN_IP>:5001/process over Wi-Fi.",
                fontSize = 11.sp,
                color = TextMuted
            )
        }
    }
}

@Composable
private fun ConfigurationCard(
    mode: String,
    onModeChange: (String) -> Unit,
    algorithm: String,
    onAlgorithmChange: (String) -> Unit
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = SlateSurface),
        border = BorderStroke(1.dp, SlateBorder),
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "ARCHITECTURE",
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.sp,
                color = TextMuted
            )
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                SelectorTile(
                    title = "Edge (3-Tier)",
                    subtitle = "Local YuNet + Signed",
                    selected = mode == "EDGE",
                    accent = CyanAccent,
                    modifier = Modifier.weight(1f),
                    onClick = { onModeChange("EDGE") }
                )
                SelectorTile(
                    title = "Cloud (2-Tier)",
                    subtitle = "Direct Raw Baseline",
                    selected = mode == "CLOUD",
                    accent = VioletNetwork,
                    modifier = Modifier.weight(1f),
                    onClick = { onModeChange("CLOUD") }
                )
            }

            Text(
                text = "DIGITAL SIGNATURE",
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.sp,
                color = TextMuted
            )
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                SelectorTile(
                    title = "ML-DSA-44",
                    subtitle = "Post-Quantum FIPS 204",
                    selected = algorithm == "ML-DSA-44",
                    accent = AmberPqc,
                    modifier = Modifier.weight(1f),
                    onClick = { onAlgorithmChange("ML-DSA-44") }
                )
                SelectorTile(
                    title = "ECDSA P-256",
                    subtitle = "Classical Elliptic Curve",
                    selected = algorithm == "ECDSA",
                    accent = EmeraldVerified,
                    modifier = Modifier.weight(1f),
                    onClick = { onAlgorithmChange("ECDSA") }
                )
            }
        }
    }
}

@Composable
private fun SelectorTile(
    title: String,
    subtitle: String,
    selected: Boolean,
    accent: Color,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Surface(
        onClick = onClick,
        shape = RoundedCornerShape(12.dp),
        color = if (selected) accent.copy(alpha = 0.14f) else SlateSurfaceAlt,
        border = BorderStroke(1.2.dp, if (selected) accent else SlateBorder),
        modifier = modifier
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(2.dp)
        ) {
            Text(
                text = title,
                fontWeight = FontWeight.Bold,
                fontSize = 13.sp,
                color = if (selected) accent else TextPrimary
            )
            Text(
                text = subtitle,
                fontSize = 11.sp,
                color = TextMuted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

@Composable
private fun LiveCaptureCard(
    lifecycleOwner: LifecycleOwner,
    hasCameraPermission: Boolean,
    lensFacing: Int,
    isCapturing: Boolean,
    cameraError: String?,
    livePitch: Float,
    liveYaw: Float,
    capturedPitch: Float,
    capturedYaw: Float,
    captureSource: String,
    selectedBytes: ByteArray?,
    previewBitmap: Bitmap?,
    result: UploadResult?,
    previewTab: Int,
    onPreviewTabChange: (Int) -> Unit,
    onRequestCameraPermission: () -> Unit,
    onFlipCamera: () -> Unit,
    onImageCaptureReady: (ImageCapture?) -> Unit,
    onCameraBindError: (String?) -> Unit,
    onShutterClick: () -> Unit,
    onRetake: () -> Unit,
    onPickGalleryForTesting: () -> Unit
) {
    val isLiveMode = previewBitmap == null

    Card(
        colors = CardDefaults.cardColors(containerColor = SlateSurface),
        border = BorderStroke(1.dp, SlateBorder),
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = if (isLiveMode) "SENSOR-BOUND VIEWFINDER" else "CAPTURED FRAME",
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.sp,
                    color = TextMuted
                )
                if (isLiveMode) {
                    StatusPill(
                        label = if (hasCameraPermission) "LIVE CAMERA" else "PERMISSION NEEDED",
                        bg = if (hasCameraPermission) EmeraldContainer else SlateSurfaceAlt,
                        fg = if (hasCameraPermission) EmeraldVerified else AmberPqc
                    )
                } else {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        selectedBytes?.let { raw ->
                            StatusPill(
                                label = formatBytes(raw.size.toLong()),
                                bg = SlateSurfaceAlt,
                                fg = TextPrimary
                            )
                        }
                        Surface(
                            onClick = onRetake,
                            shape = RoundedCornerShape(999.dp),
                            color = CyanAccent.copy(alpha = 0.16f),
                            border = BorderStroke(1.dp, CyanAccent)
                        ) {
                            Text(
                                text = "Retake",
                                color = CyanAccent,
                                fontSize = 10.5.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp)
                            )
                        }
                    }
                }
            }

            if (isLiveMode) {
                if (hasCameraPermission) {
                    InlineCameraViewfinder(
                        lifecycleOwner = lifecycleOwner,
                        lensFacing = lensFacing,
                        isCapturing = isCapturing,
                        cameraError = cameraError,
                        livePitch = livePitch,
                        liveYaw = liveYaw,
                        onFlipCamera = onFlipCamera,
                        onImageCaptureReady = onImageCaptureReady,
                        onCameraBindError = onCameraBindError,
                        onShutterClick = onShutterClick
                    )
                } else {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(240.dp)
                            .clip(RoundedCornerShape(14.dp))
                            .background(SlateSurfaceAlt)
                            .padding(20.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Text(
                                text = "Enable camera access to bind live IMU sensors directly to each captured photo.",
                                color = TextMuted,
                                fontSize = 13.sp,
                                textAlign = TextAlign.Center
                            )
                            Button(
                                onClick = onRequestCameraPermission,
                                shape = RoundedCornerShape(10.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = CyanAccent,
                                    contentColor = Color(0xFF04131E)
                                )
                            ) {
                                Text("Enable Live Camera", fontWeight = FontWeight.Bold)
                            }
                        }
                    }
                }
            } else {
                val redactedBmp = result?.redactedBitmap
                if (redactedBmp != null) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(SlateSurfaceAlt)
                            .padding(4.dp),
                        horizontalArrangement = Arrangement.spacedBy(4.dp)
                    ) {
                        listOf("Redacted", "Original", "Compare").forEachIndexed { idx, label ->
                            val active = previewTab == idx
                            Box(
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(8.dp))
                                    .background(if (active) CyanAccent else Color.Transparent)
                                    .clickable { onPreviewTabChange(idx) }
                                    .padding(vertical = 7.dp),
                                contentAlignment = Alignment.Center
                            ) {
                                Text(
                                    text = label,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = if (active) Color(0xFF04131E) else TextMuted
                                )
                            }
                        }
                    }

                    when (previewTab) {
                        0 -> PreviewImageFrame(
                            bitmap = redactedBmp,
                            badgeText = "${result.facesBlurred} faces blurred  •  ${formatBytes(result.redactedBytes)}"
                        )
                        1 -> PreviewImageFrame(
                            bitmap = previewBitmap,
                            badgeText = "Original raw  •  ${formatBytes(result.origBytes)}"
                        )
                        else -> Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(4.dp)
                            ) {
                                Text("Before (${formatBytes(result.origBytes)})", fontSize = 11.sp, color = TextMuted)
                                Image(
                                    bitmap = previewBitmap.asImageBitmap(),
                                    contentDescription = "Original image",
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(180.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(SlateBg),
                                    contentScale = ContentScale.Crop
                                )
                            }
                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(4.dp)
                            ) {
                                Text("After (${formatBytes(result.redactedBytes)})", fontSize = 11.sp, color = EmeraldVerified)
                                Image(
                                    bitmap = redactedBmp.asImageBitmap(),
                                    contentDescription = "Redacted image",
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(180.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(SlateBg),
                                    contentScale = ContentScale.Crop
                                )
                            }
                        }
                    }
                } else {
                    val badge = if (captureSource == "camera") {
                        String.format(
                            Locale.US,
                            "Shutter locked • Pitch %+.1f° | Yaw %+.1f°",
                            capturedPitch,
                            capturedYaw
                        )
                    } else {
                        "Gallery import (testing) • ${formatBytes((selectedBytes?.size ?: 0).toLong())}"
                    }
                    PreviewImageFrame(bitmap = previewBitmap, badgeText = badge)
                }
            }

            // Secondary muted action strictly for emulator / convenience testing
            Box(
                modifier = Modifier.fillMaxWidth(),
                contentAlignment = Alignment.Center
            ) {
                TextButton(
                    onClick = onPickGalleryForTesting,
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 2.dp)
                ) {
                    Text(
                        text = "Gallery (for testing)",
                        fontSize = 12.sp,
                        color = TextMuted
                    )
                }
            }
        }
    }
}

@Composable
private fun InlineCameraViewfinder(
    lifecycleOwner: LifecycleOwner,
    lensFacing: Int,
    isCapturing: Boolean,
    cameraError: String?,
    livePitch: Float,
    liveYaw: Float,
    onFlipCamera: () -> Unit,
    onImageCaptureReady: (ImageCapture?) -> Unit,
    onCameraBindError: (String?) -> Unit,
    onShutterClick: () -> Unit
) {
    val context = LocalContext.current
    val cameraProviderFuture = remember { ProcessCameraProvider.getInstance(context) }
    var previewView by remember { mutableStateOf<PreviewView?>(null) }

    DisposableEffect(previewView, lifecycleOwner, lensFacing) {
        val pv = previewView
        if (pv != null) {
            val executor = ContextCompat.getMainExecutor(context)
            cameraProviderFuture.addListener(
                {
                    runCatching {
                        val cameraProvider = cameraProviderFuture.get()
                        val preview = Preview.Builder().build().also {
                            it.surfaceProvider = pv.surfaceProvider
                        }
                        val capture = ImageCapture.Builder()
                            .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                            .build()

                        val requestedSelector = CameraSelector.Builder()
                            .requireLensFacing(lensFacing)
                            .build()
                        val activeSelector = when {
                            cameraProvider.hasCamera(requestedSelector) -> requestedSelector
                            cameraProvider.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA) ->
                                CameraSelector.DEFAULT_BACK_CAMERA
                            cameraProvider.hasCamera(CameraSelector.DEFAULT_FRONT_CAMERA) ->
                                CameraSelector.DEFAULT_FRONT_CAMERA
                            else -> throw IllegalStateException("No camera available on this device")
                        }

                        cameraProvider.unbindAll()
                        cameraProvider.bindToLifecycle(
                            lifecycleOwner,
                            activeSelector,
                            preview,
                            capture
                        )
                        onImageCaptureReady(capture)
                        onCameraBindError(null)
                    }.onFailure { exc ->
                        onImageCaptureReady(null)
                        onCameraBindError(exc.message ?: "Unable to initialize camera")
                    }
                },
                executor
            )
        }

        onDispose {
            onImageCaptureReady(null)
            if (cameraProviderFuture.isDone) {
                runCatching { cameraProviderFuture.get().unbindAll() }
            }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(290.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(SlateBg)
    ) {
        AndroidView(
            factory = { ctx ->
                PreviewView(ctx).apply {
                    implementationMode = PreviewView.ImplementationMode.COMPATIBLE
                    scaleType = PreviewView.ScaleType.FILL_CENTER
                }.also { previewView = it }
            },
            modifier = Modifier.fillMaxSize()
        )

        // Top-left live sensor HUD
        Surface(
            color = Color(0xB30B101B),
            shape = RoundedCornerShape(8.dp),
            modifier = Modifier
                .align(Alignment.TopStart)
                .padding(10.dp)
        ) {
            Text(
                text = String.format(Locale.US, "P %+.1f°  Y %+.1f°", livePitch, liveYaw),
                color = CyanAccent,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                fontFamily = FontFamily.Monospace,
                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
            )
        }

        // Top-right camera lens switcher
        Surface(
            onClick = onFlipCamera,
            color = Color(0xB30B101B),
            shape = RoundedCornerShape(8.dp),
            border = BorderStroke(1.dp, SlateBorder),
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(10.dp)
        ) {
            Text(
                text = if (lensFacing == CameraSelector.LENS_FACING_BACK) "Front Cam" else "Back Cam",
                color = TextPrimary,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
            )
        }

        cameraError?.let { err ->
            Surface(
                color = ErrorContainer.copy(alpha = 0.92f),
                shape = RoundedCornerShape(10.dp),
                modifier = Modifier
                    .align(Alignment.Center)
                    .padding(horizontal = 16.dp)
            ) {
                Text(
                    text = err,
                    color = ErrorText,
                    fontSize = 12.sp,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(12.dp)
                )
            }
        }

        // Bottom-center circular shutter button
        Box(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(bottom = 14.dp)
                .size(64.dp)
                .clip(CircleShape)
                .border(3.dp, Color.White, CircleShape)
                .background(Color(0x550B101B))
                .clickable(enabled = !isCapturing && cameraError == null) { onShutterClick() },
            contentAlignment = Alignment.Center
        ) {
            if (isCapturing) {
                CircularProgressIndicator(
                    modifier = Modifier.size(26.dp),
                    strokeWidth = 2.5.dp,
                    color = CyanAccent
                )
            } else {
                Box(
                    modifier = Modifier
                        .size(48.dp)
                        .clip(CircleShape)
                        .background(Color.White)
                )
            }
        }
    }
}

@Composable
private fun PreviewImageFrame(bitmap: Bitmap, badgeText: String) {
    Box(
        modifier = Modifier
            .fillMaxWidth()
            .height(230.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(SlateBg)
    ) {
        Image(
            bitmap = bitmap.asImageBitmap(),
            contentDescription = badgeText,
            modifier = Modifier.fillMaxSize(),
            contentScale = ContentScale.Fit
        )
        Surface(
            color = Color(0xCC0B101B),
            shape = RoundedCornerShape(8.dp),
            modifier = Modifier
                .align(Alignment.BottomStart)
                .padding(8.dp)
        ) {
            Text(
                text = badgeText,
                color = TextPrimary,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
            )
        }
    }
}

@Composable
private fun ResultsDashboard(
    res: UploadResult,
    showRawJson: Boolean,
    onToggleRawJson: () -> Unit
) {
    val isVerified = res.status.equals("verified", ignoreCase = true)
    val bannerColor = if (isVerified) EmeraldContainer else ErrorContainer
    val bannerBorder = if (isVerified) EmeraldVerified else CoralVerify

    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        // 1. Provenance Verification Banner
        Card(
            colors = CardDefaults.cardColors(containerColor = bannerColor),
            border = BorderStroke(1.dp, bannerBorder),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "${res.status.uppercase()}  •  ${if (res.mode == "EDGE") "3-TIER" else "2-TIER"}",
                        fontWeight = FontWeight.ExtraBold,
                        fontSize = 14.sp,
                        color = if (isVerified) Color(0xFFA7F3D0) else ErrorText
                    )
                    StatusPill(
                        label = res.algorithm,
                        bg = Color(0x33FFFFFF),
                        fg = TextPrimary
                    )
                }
                Text(
                    text = "Signer: ${res.edgeId}   •   Capture: ${res.captureId.take(8)}...",
                    fontSize = 12.sp,
                    color = TextPrimary,
                    fontFamily = FontFamily.Monospace
                )
                if (res.sha256Prefix.isNotEmpty()) {
                    Text(
                        text = "SHA-256 (redacted): ${res.sha256Prefix}...",
                        fontSize = 11.sp,
                        color = TextPrimary.copy(alpha = 0.85f),
                        fontFamily = FontFamily.Monospace
                    )
                }
                if (res.recordedPitch != null && res.recordedYaw != null) {
                    Text(
                        text = String.format(
                            Locale.US,
                            "Signed Attitude: Pitch %+.1f° | Yaw %+.1f°",
                            res.recordedPitch,
                            res.recordedYaw
                        ),
                        fontSize = 11.sp,
                        color = TextPrimary.copy(alpha = 0.85f)
                    )
                }
                res.storagePath?.let { path ->
                    Text(
                        text = "Storage: $path",
                        fontSize = 11.sp,
                        color = TextPrimary.copy(alpha = 0.8f),
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }

        // 2. 2x2 KPI Grid
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            KpiCard(
                label = "CLIENT E2E",
                value = "${res.clientE2eMs} ms",
                subtext = if (res.mode == "EDGE") "Client → Edge → Cloud" else "Client → Cloud",
                accent = CyanAccent,
                modifier = Modifier.weight(1f)
            )
            KpiCard(
                label = "BANDWIDTH SAVED",
                value = String.format(Locale.US, "%.1f%%", res.bandwidthSavedPct),
                subtext = "${formatBytes(res.origBytes)} → ${formatBytes(res.redactedBytes)}",
                accent = if (res.bandwidthSavedPct > 0) EmeraldVerified else TextMuted,
                modifier = Modifier.weight(1f)
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            KpiCard(
                label = "FACES REDACTED",
                value = "${res.facesBlurred}",
                subtext = if (res.mode == "EDGE") "Local YuNet (Private)" else "Cloud YuNet (Raw Sent)",
                accent = BlueCv,
                modifier = Modifier.weight(1f)
            )
            KpiCard(
                label = "SIGNATURE SIZE",
                value = "${res.signatureBytes} B",
                subtext = res.algorithm,
                accent = AmberPqc,
                modifier = Modifier.weight(1f)
            )
        }

        // 3. Latency Breakdown Bar + Legend
        Card(
            colors = CardDefaults.cardColors(containerColor = SlateSurface),
            border = BorderStroke(1.dp, SlateBorder),
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Text(
                    text = "LATENCY BREAKDOWN",
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.sp,
                    color = TextMuted
                )

                val totalSegMs = max(1.0, res.segments.sumOf { it.ms })
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(14.dp)
                        .clip(RoundedCornerShape(7.dp))
                        .background(SlateSurfaceAlt)
                ) {
                    res.segments.filter { it.ms > 0.0 }.forEach { seg ->
                        val weight = (seg.ms / totalSegMs).toFloat().coerceAtLeast(0.02f)
                        Box(
                            modifier = Modifier
                                .weight(weight)
                                .fillMaxHeight()
                                .background(seg.color)
                        )
                    }
                }

                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    res.segments.forEach { seg ->
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(9.dp)
                                        .clip(CircleShape)
                                        .background(seg.color)
                                )
                                Text(
                                    text = seg.label,
                                    fontSize = 12.sp,
                                    color = TextPrimary
                                )
                            }
                            Text(
                                text = String.format(Locale.US, "%.1f ms", seg.ms),
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                                fontFamily = FontFamily.Monospace,
                                color = TextPrimary
                            )
                        }
                    }
                }

                HorizontalDivider(color = SlateBorder)

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { onToggleRawJson() }
                        .padding(vertical = 2.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "Inspect Raw JSON & Manifest",
                        fontSize = 12.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = CyanAccent
                    )
                    Text(
                        text = if (showRawJson) "▲" else "▼",
                        fontSize = 11.sp,
                        color = CyanAccent
                    )
                }

                AnimatedVisibility(visible = showRawJson) {
                    Text(
                        text = res.rawJsonPretty,
                        fontFamily = FontFamily.Monospace,
                        fontSize = 10.5.sp,
                        lineHeight = 14.sp,
                        color = TextMuted,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(SlateBg)
                            .padding(10.dp)
                    )
                }
            }
        }
    }
}

@Composable
private fun KpiCard(
    label: String,
    value: String,
    subtext: String,
    accent: Color,
    modifier: Modifier = Modifier
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = SlateSurface),
        border = BorderStroke(1.dp, SlateBorder),
        shape = RoundedCornerShape(14.dp),
        modifier = modifier
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Text(
                text = label,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 0.8.sp,
                color = TextMuted
            )
            Text(
                text = value,
                fontSize = 20.sp,
                fontWeight = FontWeight.ExtraBold,
                color = accent
            )
            Text(
                text = subtext,
                fontSize = 11.sp,
                color = TextMuted,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis
            )
        }
    }
}

@Composable
private fun StatusPill(label: String, bg: Color, fg: Color) {
    Surface(
        color = bg,
        shape = RoundedCornerShape(999.dp)
    ) {
        Text(
            text = label,
            color = fg,
            fontSize = 10.5.sp,
            fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 3.dp)
        )
    }
}

private fun decodeSampledBitmap(bytes: ByteArray, maxDim: Int): Bitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    var sampleSize = 1
    while (bounds.outWidth / sampleSize > maxDim || bounds.outHeight / sampleSize > maxDim) {
        sampleSize *= 2
    }
    val opts = BitmapFactory.Options().apply { inSampleSize = sampleSize }
    val bmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts) ?: return null
    val orientation = runCatching {
        ExifInterface(ByteArrayInputStream(bytes)).getAttributeInt(
            ExifInterface.TAG_ORIENTATION,
            ExifInterface.ORIENTATION_NORMAL
        )
    }.getOrDefault(ExifInterface.ORIENTATION_NORMAL)

    val degrees = when (orientation) {
        ExifInterface.ORIENTATION_ROTATE_90 -> 90f
        ExifInterface.ORIENTATION_ROTATE_180 -> 180f
        ExifInterface.ORIENTATION_ROTATE_270 -> 270f
        else -> 0f
    }
    if (degrees == 0f) return bmp
    val matrix = Matrix().apply { postRotate(degrees) }
    return Bitmap.createBitmap(bmp, 0, 0, bmp.width, bmp.height, matrix, true)
}

private fun formatBytes(bytes: Long): String {
    return when {
        bytes >= 1024L * 1024L -> String.format(Locale.US, "%.2f MB", bytes / (1024.0 * 1024.0))
        bytes >= 1024L -> String.format(Locale.US, "%.1f KB", bytes / 1024.0)
        else -> "$bytes B"
    }
}

/**
 * Uploads the captured image and sensor metadata via multipart/form-data
 * to either the local Edge node (3-Tier) or the Cloud Run backend (2-Tier).
 */
private suspend fun uploadImage(
    url: String,
    mode: String,
    imageBytes: ByteArray,
    uid: String,
    algorithm: String,
    pitch: Float,
    yaw: Float,
    captureSource: String
): UploadResult = withContext(Dispatchers.IO) {
    val clientLabel = if (Build.FINGERPRINT.contains("generic") || Build.MODEL.contains("Emulator")) {
        "android-emulator"
    } else {
        "android-${Build.MODEL}"
    }
    val metadataJson = JSONObject()
        .put("pitch", pitch.toDouble())
        .put("yaw", yaw.toDouble())
        .put("client", clientLabel)
        .put("capture_source", captureSource)
        .toString()

    val requestBody = MultipartBody.Builder()
        .setType(MultipartBody.FORM)
        .addFormDataPart(
            "image",
            "capture.jpg",
            imageBytes.toRequestBody("image/jpeg".toMediaType())
        )
        .addFormDataPart("uid", uid)
        .addFormDataPart("algorithm", algorithm)
        .addFormDataPart("metadata", metadataJson)
        .build()

    val request = Request.Builder()
        .url(url)
        .post(requestBody)
        .build()

    val startMs = SystemClock.elapsedRealtime()
    httpClient.newCall(request).execute().use { response ->
        val elapsedMs = SystemClock.elapsedRealtime() - startMs
        val rawBody = response.body?.string() ?: ""
        if (!response.isSuccessful) {
            throw RuntimeException("HTTP ${response.code}: $rawBody")
        }

        val json = JSONObject(rawBody)
        val status = json.optString("status", "unknown")
        val captureId = json.optString("capture_id", "")
        val storagePath = json.optString("storage_path", "").ifEmpty { null }
        val manifestObj = json.optJSONObject("manifest") ?: JSONObject()
        val metricsObj = json.optJSONObject("metrics") ?: JSONObject()

        val edgeId = manifestObj.optString("edge_id", if (mode == "EDGE") "edge" else "cloud-direct")
        val sha256Prefix = manifestObj.optString("sha256_redacted", "").take(12)
        val redactionObj = manifestObj.optJSONObject("redaction")
        val facesBlurred = redactionObj?.optInt("faces_blurred", 0) ?: 0
        val devMeta = manifestObj.optJSONObject("device_metadata")
        val recordedPitch = if (devMeta != null && devMeta.has("pitch")) devMeta.optDouble("pitch") else null
        val recordedYaw = if (devMeta != null && devMeta.has("yaw")) devMeta.optDouble("yaw") else null

        val origBytes = metricsObj.optLong("orig_bytes", imageBytes.size.toLong())
        val redactedBytes = metricsObj.optLong("redacted_bytes", origBytes)
        val bandwidthSavedPct = if (mode == "EDGE") {
            metricsObj.optDouble("bandwidth_saved_pct", 0.0)
        } else {
            0.0
        }
        val signatureBytes = metricsObj.optInt("signature_bytes", 0)

        val cvMs = metricsObj.optDouble("cv_ms", 0.0)
        val signMs = metricsObj.optDouble("sign_ms", 0.0)
        val cloudMetrics = metricsObj.optJSONObject("cloud_metrics")
        val verifyMs = cloudMetrics?.optDouble("verify_ms", 0.0) ?: 0.0
        val firebaseMs = cloudMetrics?.optDouble("firebase_ms", 0.0)
            ?: metricsObj.optDouble("firebase_ms", 0.0)
        val networkMs = max(0.0, elapsedMs.toDouble() - (cvMs + signMs + verifyMs + firebaseMs))

        val segments = buildList {
            add(LatencySegment("CV Redaction (YuNet)", cvMs, BlueCv))
            add(LatencySegment("Signing ($algorithm)", signMs, AmberPqc))
            if (mode == "EDGE") {
                add(LatencySegment("Cloud Signature Verify", verifyMs, CoralVerify))
            }
            add(LatencySegment("Firebase Storage + RTDB", firebaseMs, EmeraldVerified))
            add(LatencySegment("Network / Transfer", networkMs, VioletNetwork))
        }

        val redactedB64 = json.optString("redacted_image_b64", "")
        val redactedBmp = if (redactedB64.isNotEmpty()) {
            val decoded = Base64.decode(redactedB64, Base64.DEFAULT)
            decodeSampledBitmap(decoded, maxDim = 1440)
        } else {
            null
        }

        val displayJson = JSONObject()
            .put("capture_id", captureId)
            .put("status", status)
            .put("manifest", manifestObj)
            .put("metrics", metricsObj)

        UploadResult(
            status = status,
            mode = mode,
            algorithm = algorithm,
            captureId = captureId,
            edgeId = edgeId,
            sha256Prefix = sha256Prefix,
            storagePath = storagePath,
            clientE2eMs = elapsedMs,
            origBytes = origBytes,
            redactedBytes = redactedBytes,
            bandwidthSavedPct = bandwidthSavedPct,
            facesBlurred = facesBlurred,
            signatureBytes = signatureBytes,
            recordedPitch = recordedPitch,
            recordedYaw = recordedYaw,
            segments = segments,
            rawJsonPretty = displayJson.toString(2),
            redactedBitmap = redactedBmp
        )
    }
}
