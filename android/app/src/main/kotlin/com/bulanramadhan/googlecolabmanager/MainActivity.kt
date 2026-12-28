package com.bulanramadhan.googlecolabmanager

import android.accounts.Account
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.ClearTokenRequest
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.Scope
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private val authorizationChannel = "com.bulanramadhan.googlecolabmanager/google_authorization"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, authorizationChannel)
            .setMethodCallHandler(::handleAuthorizationCall)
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
                            // Never launch an account picker or consent UI during startup.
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
