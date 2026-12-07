package com.edgesign.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.util.Locale
import java.util.concurrent.TimeUnit

// 10.0.2.2 maps to the host machine's localhost from inside the Android Emulator
private const val EDGE_URL = "http://127.0.0.1:5001/process"
private const val CLOUD_URL = "https://edgesign-cloud-256095182162.europe-west1.run.app/process-direct"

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
            MaterialTheme {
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

data class UploadResult(
    val status: String,
    val storagePath: String?,
    val clientE2eMs: Long,
    val metricsPretty: String,
    val redactedBitmap: Bitmap?
)

@Composable
fun EdgeSignScreen(pitch: Float, yaw: Float) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val scrollState = rememberScrollState()

    var mode by remember { mutableStateOf("EDGE") } // "EDGE" (3-Tier) or "CLOUD" (2-Tier)
    var algorithm by remember { mutableStateOf("ML-DSA-44") } // "ML-DSA-44" or "ECDSA"
    var selectedBytes by remember { mutableStateOf<ByteArray?>(null) }
    var previewBitmap by remember { mutableStateOf<Bitmap?>(null) }
    var isLoading by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<UploadResult?>(null) }

    // Gallery picker: preserves raw JPEG bytes for accurate bandwidth benchmarking
    val galleryLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri: Uri? ->
        uri?.let {
            val bytes = context.contentResolver.openInputStream(it)?.use { stream ->
                stream.readBytes()
            }
            if (bytes != null) {
                selectedBytes = bytes
                previewBitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                result = null
                errorMsg = null
            }
        }
    }

    // Quick camera capture using the device or emulator virtual camera
    val cameraLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.TakePicturePreview()
    ) { bitmap: Bitmap? ->
        bitmap?.let {
            val out = ByteArrayOutputStream()
            it.compress(Bitmap.CompressFormat.JPEG, 92, out)
            selectedBytes = out.toByteArray()
            previewBitmap = it
            result = null
            errorMsg = null
        }
    }

    Scaffold { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(scrollState)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                text = "EdgeSign Client",
                fontSize = 24.sp,
                fontWeight = FontWeight.Bold
            )

            // Live device orientation telemetry
            Text(
                text = String.format(Locale.US, "Sensors — Pitch: %.1f° | Yaw: %.1f°", pitch, yaw),
                fontSize = 13.sp,
                color = Color.Gray
            )

            // Architecture mode selector
            Text("Pipeline Architecture", fontWeight = FontWeight.SemiBold)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ModeButton(
                    label = "Edge (3-Tier)",
                    selected = mode == "EDGE",
                    modifier = Modifier.weight(1f),
                    onClick = { mode = "EDGE" }
                )
                ModeButton(
                    label = "Cloud (2-Tier)",
                    selected = mode == "CLOUD",
                    modifier = Modifier.weight(1f),
                    onClick = { mode = "CLOUD" }
                )
            }

            // Cryptographic signature algorithm selector
            Text("Signature Algorithm", fontWeight = FontWeight.SemiBold)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ModeButton(
                    label = "ML-DSA-44 (PQC)",
                    selected = algorithm == "ML-DSA-44",
                    modifier = Modifier.weight(1f),
                    onClick = { algorithm = "ML-DSA-44" }
                )
                ModeButton(
                    label = "ECDSA (P-256)",
                    selected = algorithm == "ECDSA",
                    modifier = Modifier.weight(1f),
                    onClick = { algorithm = "ECDSA" }
                )
            }

            // Image source actions
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = { galleryLauncher.launch("image/*") },
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Gallery")
                }
                OutlinedButton(
                    onClick = { cameraLauncher.launch(null) },
                    modifier = Modifier.weight(1f)
                ) {
                    Text("Camera")
                }
            }

            // Preview of the selected input image
            previewBitmap?.let { bmp ->
                Text(
                    text = "Selected image (${selectedBytes?.size ?: 0} bytes)",
                    fontSize = 12.sp,
                    color = Color.Gray
                )
                Image(
                    bitmap = bmp.asImageBitmap(),
                    contentDescription = "Selected input image",
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(180.dp),
                    contentScale = ContentScale.Fit
                )
            }

            // Submit request to Edge or Cloud endpoint
            Button(
                onClick = {
                    val bytes = selectedBytes ?: return@Button
                    isLoading = true
                    errorMsg = null
                    result = null
                    val targetUrl = if (mode == "EDGE") EDGE_URL else CLOUD_URL
                    val uid = if (mode == "EDGE") "android-3tier" else "android-2tier"

                    scope.launch {
                        try {
                            result = uploadImage(
                                url = targetUrl,
                                imageBytes = bytes,
                                uid = uid,
                                algorithm = algorithm,
                                pitch = pitch,
                                yaw = yaw
                            )
                        } catch (e: Exception) {
                            errorMsg = e.message ?: "Unknown network error"
                        } finally {
                            isLoading = false
                        }
                    }
                },
                enabled = selectedBytes != null && !isLoading,
                modifier = Modifier.fillMaxWidth()
            ) {
                if (isLoading) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.dp,
                        color = Color.White
                    )
                    Spacer(Modifier.width(8.dp))
                    Text("Processing...")
                } else {
                    Text("Sign & Upload (${if (mode == "EDGE") "3-Tier" else "2-Tier"})")
                }
            }

            // Error banner
            errorMsg?.let { err ->
                Card(colors = CardDefaults.cardColors(containerColor = Color(0xFFFFEBEE))) {
                    Text(
                        text = "Error: $err",
                        color = Color(0xFFB71C1C),
                        modifier = Modifier.padding(12.dp),
                        fontSize = 13.sp
                    )
                }
            }

            // Verification status, redacted preview, and latency metrics
            result?.let { res ->
                val isVerified = res.status == "verified"
                Card(
                    colors = CardDefaults.cardColors(
                        containerColor = if (isVerified) Color(0xFFE8F5E9) else Color(0xFFFFF3E0)
                    ),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Text(
                            text = "Status: ${res.status.uppercase()}",
                            fontWeight = FontWeight.Bold,
                            color = if (isVerified) Color(0xFF1B5E20) else Color(0xFFE65100)
                        )
                        Text(
                            text = "Client E2E Latency: ${res.clientE2eMs} ms",
                            fontWeight = FontWeight.SemiBold
                        )
                        res.storagePath?.let {
                            Text(text = "Firebase Path: $it", fontSize = 12.sp)
                        }
                        res.redactedBitmap?.let { redacted ->
                            Text("Redacted output (from Edge):", fontSize = 12.sp, color = Color.Gray)
                            Image(
                                bitmap = redacted.asImageBitmap(),
                                contentDescription = "Redacted output image",
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(180.dp),
                                contentScale = ContentScale.Fit
                            )
                        }
                        HorizontalDivider()
                        Text(
                            text = res.metricsPretty,
                            fontFamily = FontFamily.Monospace,
                            fontSize = 11.sp
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ModeButton(
    label: String,
    selected: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    if (selected) {
        Button(onClick = onClick, modifier = modifier) { Text(label, fontSize = 12.sp) }
    } else {
        OutlinedButton(onClick = onClick, modifier = modifier) { Text(label, fontSize = 12.sp) }
    }
}

/**
 * Uploads the captured image and sensor metadata via multipart/form-data
 * to either the local Edge node (3-Tier) or the Cloud Run backend (2-Tier).
 */
private suspend fun uploadImage(
    url: String,
    imageBytes: ByteArray,
    uid: String,
    algorithm: String,
    pitch: Float,
    yaw: Float
): UploadResult = withContext(Dispatchers.IO) {
    val metadataJson = JSONObject()
        .put("pitch", pitch.toDouble())
        .put("yaw", yaw.toDouble())
        .put("client", "android-emulator")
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
        val storagePath = json.optString("storage_path", "").ifEmpty { null }
        val metricsObj = json.optJSONObject("metrics") ?: JSONObject()

        val redactedB64 = json.optString("redacted_image_b64", "")
        val redactedBmp = if (redactedB64.isNotEmpty()) {
            val decoded = Base64.decode(redactedB64, Base64.DEFAULT)
            BitmapFactory.decodeByteArray(decoded, 0, decoded.size)
        } else {
            null
        }

        UploadResult(
            status = status,
            storagePath = storagePath,
            clientE2eMs = elapsedMs,
            metricsPretty = metricsObj.toString(2),
            redactedBitmap = redactedBmp
        )
    }
}