package com.bulanramadhan.googlecolabmanager

import android.accounts.Account
import android.os.Handler
import android.os.Looper
import com.chaquo.python.android.AndroidPlatform
import com.chaquo.python.Python
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.ClearTokenRequest
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.Scope
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.EOFException
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class MainActivity : FlutterActivity() {
    private val authorizationChannel = "com.bulanramadhan.googlecolabmanager/google_authorization"
    private val localPythonChannel = "com.bulanramadhan.googlecolabmanager/local_python"
    private val localPythonExecutor = Executors.newSingleThreadExecutor()
    private val mainHandler = Handler(Looper.getMainLooper())
    private lateinit var localPythonMethodChannel: MethodChannel

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, authorizationChannel)
            .setMethodCallHandler(::handleAuthorizationCall)
        localPythonMethodChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger, localPythonChannel)
        localPythonMethodChannel.setMethodCallHandler(::handleLocalPythonCall)
    }

    private fun handleLocalPythonCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "executeFile" -> {
                val path = call.argument<String>("path")?.trim()
                val projectRoot = call.argument<String>("projectRoot")?.trim()
                if (path.isNullOrEmpty() || projectRoot.isNullOrEmpty()) {
                    result.error("INVALID_ARGUMENT", "A project file path is required.", null)
                    return
                }
                localPythonExecutor.execute {
                    try {
                        LocalPythonInput.setRequester { prompt -> requestInputFromFlutter(prompt) }
                        if (!Python.isStarted()) {
                            Python.start(AndroidPlatform(applicationContext))
                        }
                        val response = Python.getInstance()
                            .getModule("local_runner")
                            .callAttr("execute_file", path, projectRoot)
                            .toString()
                        mainHandler.post { result.success(response) }
                    } catch (error: Throwable) {
                        mainHandler.post {
                            result.error(
                                "LOCAL_PYTHON_FAILED",
                                error.message ?: "Could not start the embedded Python runtime.",
                                null
                            )
                        }
                    } finally {
                        LocalPythonInput.setRequester(null)
                    }
                }
            }
            else -> result.notImplemented()
        }
    }

    /**
     * Called by Python's input() replacement on the Python worker thread.
     * Flutter displays the prompt and returns the user's response asynchronously.
     */
    private fun requestInputFromFlutter(prompt: String): String {
        val latch = CountDownLatch(1)
        var answer: String? = null
        var failure: String? = null

        mainHandler.post {
            localPythonMethodChannel.invokeMethod(
                "requestInput",
                mapOf("prompt" to prompt),
                object : MethodChannel.Result {
                    override fun success(value: Any?) {
                        answer = value as? String
                        latch.countDown()
                    }

                    override fun error(code: String, message: String?, details: Any?) {
                        failure = message ?: code
                        latch.countDown()
                    }

                    override fun notImplemented() {
                        failure = "The app does not have an input dialog handler."
                        latch.countDown()
                    }
                }
            )
        }

        if (!latch.await(10, TimeUnit.MINUTES)) {
            throw RuntimeException("Timed out waiting for input from the app.")
        }
        failure?.let { throw RuntimeException(it) }
        return answer ?: throw EOFException("Input was cancelled by the user.")
    }

    override fun onDestroy() {
        LocalPythonInput.setRequester(null)
        localPythonExecutor.shutdownNow()
        super.onDestroy()
    }

    private fun handleAuthorizationCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "getAccessToken" -> {
                val email = call.argument<String>("email")?.trim()
                val scope = call.argument<String>("scope")?.trim()
                if (email.isNullOrEmpty() || scope.isNullOrEmpty()) {
                    result.error("INVALID_ARGUMENT", "A saved Google email and OAuth scope are required.", null)
                    return
                }

                val request = AuthorizationRequest.builder()
                    .setAccount(Account(email, "com.google"))
                    .setRequestedScopes(listOf(Scope(scope)))
                    .build()

                Identity.getAuthorizationClient(this)
                    .authorize(request)
                    .addOnSuccessListener { authorization ->
                        if (authorization.hasResolution()) {
                            result.success(mapOf("status" to "interaction_required"))
                        } else {
                            val token = authorization.accessToken
                            if (token.isNullOrEmpty()) {
                                result.success(mapOf("status" to "no_token"))
                            } else {
                                result.success(mapOf("status" to "authorized", "accessToken" to token))
                            }
                        }
                    }
                    .addOnFailureListener { error ->
                        result.error("AUTHORIZATION_FAILED", error.message ?: "Google authorization failed.", null)
                    }
            }

            "clearAccessToken" -> {
                val token = call.argument<String>("accessToken")
                if (token.isNullOrEmpty()) {
                    result.error("INVALID_ARGUMENT", "An access token is required.", null)
                    return
                }
                val request = ClearTokenRequest.builder().setToken(token).build()
                Identity.getAuthorizationClient(this)
                    .clearToken(request)
                    .addOnSuccessListener { result.success(true) }
                    .addOnFailureListener { error ->
                        result.error("TOKEN_CLEAR_FAILED", error.message ?: "Could not clear the rejected token.", null)
                    }
            }

            else -> result.notImplemented()
        }
    }
}
